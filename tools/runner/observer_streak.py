"""#3759: a finding the AI observer keeps repeating gets ONE escalation, deterministic, no model (owner order, Fable review).
A round = one trusted observer comment (the cloud feed on the ai-observer issue). A finding is matched by the issue/PR number it names (the first #n),
never by its wording or kind; the owner role is the one written in the finding line (`-> orchestrator: ...`; `owner` becomes orchestrator, the
observer never goes to the owner, #899). Rules:
- 3 of the last 4 rounds name the item -> one escalation; at most MAX_PER_DAY (3) escalations a day (the rest wait for the next day).
- Escalation = a comment on the named item (never a new issue, never the `manual` label). Only a finding that names no item opens ONE issue
  (matched by its normalised text; while that issue is open nothing more; after it is closed 3 new rounds of the last 4 are needed). The role is told once.
- A trusted `ANSWER ...: declined: <reason>` comment on the item silences its findings while the item is unchanged (not updated after that comment).
- The issue/comment text goes through scrub (the kid's name); it holds only the finding line and the feed link, never play data."""
import re, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
WINDOW, NEED, MAX_PER_DAY = 4, 3, 3
ROLES = ("orchestrator", "worker", "inbox", "inspector", "reviewer")
DECLINED = re.compile(r"^\s*(?:OBSERVER\s*:|ANSWER\b[^:\n]*:)\s*declined\s*:\s*\S", re.M | re.I)

def role(finding):
    """The doer written after `->` (first word of the fix part); `owner`, none or unknown -> orchestrator (observer findings never go to the owner)."""
    m = re.match(r"\s*(?:the\s+)?([a-z]+)", finding.split("->", 1)[1].lower()) if "->" in finding else None
    return m[1] if m and m[1] in ROLES else "orchestrator"

def item(finding):
    """'#n' = the first issue/PR number of the finding, or None when it names none."""
    m = re.search(r"#(\d+)", re.sub(r"^OBSERVER:\s*", "", finding))
    return f"#{m[1]}" if m else None

def text_key(finding):
    t = re.sub(r"^OBSERVER:\s*", "", finding).lower().split("->")[0]
    return "-|" + re.sub(r"[^a-z0-9א-ת]+", " ", t).strip()[:40]

def marker(it): return f"[observer-streak {it}]"

def trusted(comments):
    import trust
    return [c for c in comments if isinstance(c, dict) and trust.ok(c)]

def process_round(findings, st, io, feed, day=""):
    """One observer round. st = the state dict (mutated, JSON-safe); io: comment/create/tell/issue_state/find_open/declined; feed = link text; day = 'YYYY-MM-DD'.
    -> list of escalations [(item, number or None)]."""
    items = {}
    for f in findings or []:
        k = item(f) or text_key(f)
        if k not in items: items[k] = f
    ent = st.setdefault("items", {}); esc = st.setdefault("esc", {})
    esc_n = esc.get(day, 0); esc.clear(); esc[day] = esc_n          # the counter keeps today only
    for k in [k for k in ent if k not in items]:
        if ent[k].get("issue"): ent[k]["hist"] = (ent[k].get("hist", []) + [0])[-WINDOW:]
        else:
            ent[k]["hist"] = (ent[k].get("hist", []) + [0])[-WINDOW:]
            if not any(ent[k]["hist"]): del ent[k]
    done = []
    for k, f in items.items():
        e = ent.setdefault(k, {"hist": [], "issue": 0})
        e["hist"] = (e["hist"] + [1])[-WINDOW:]
        if sum(e["hist"]) < NEED: continue
        if k.startswith("#") and io.declined(int(k[1:])):            # answered `declined` and unchanged since: silent (read only when it would escalate)
            e["hist"] = []; continue
        if k.startswith("#") and getattr(io, "tracked", lambda k: False)(k):   # #4827: it already has an open tracked finding issue: told once, never again
            e["hist"] = []; continue
        if e.get("issue"):
            if io.issue_state(e["issue"]) != "closed": continue      # its own open issue: nothing more
            e["issue"] = 0; e["hist"] = [1]                          # closed: 3 NEW rounds count from here
            continue
        if esc[day] >= MAX_PER_DAY: continue                         # daily cap: it waits for the next day
        r = role(f)
        if k.startswith("#"):
            n = int(k[1:])
            io.comment(n, escalation_text(k, f, feed, r)); done.append((k, None))
        else:
            old = io.find_open(marker(k))
            if old: e["issue"] = old; e["hist"] = []; continue
            n = io.create(*issue_text(k, f, feed, r)); e["issue"] = n; done.append((k, n))
        esc[day] += 1; e["hist"] = []
        io.tell(r, f"[observer-streak] {k}: the observer reported it in {NEED} of the last {WINDOW} rounds; you own it ({r}). {feed}")
    return done

def escalation_text(k, finding, feed, r):
    import scrub
    return scrub.scrub(f"The AI observer reported this {NEED} times in the last {WINDOW} rounds: {finding}\n\nFeed: {feed}\n\nOwner role: **{r}**. "
                       f"To stop these, answer on this item with a line `ANSWER <n>: declined: <reason>`; it stays quiet until the item changes.")

def issue_text(k, finding, feed, r):
    """(title, body, labels) for a finding that names no item. No `manual` label."""
    import scrub
    title = f"Observer finding repeated {NEED} of {WINDOW} rounds {marker(k)}"
    body = (f"The AI observer reported the same finding {NEED} of the last {WINDOW} rounds (it names no issue or PR).\n\nSeen: {finding}\n\nFeed: {feed}\n\n"
            f"Owner role: **{r}** (the role written in the finding line). Close this issue when the problem is fixed.")
    return scrub.scrub(title), scrub.scrub(body), []

class LiveIO:
    """Real gh / msg.py. Filing goes through tools/file.py (duplicate check, labels); the title marker is the exact-problem key."""
    def __init__(self, run=None):
        import runner as R
        self.R = R; self.run = run or R.run
    def _gh(self, *a):
        return self.run(["gh", *a, "--repo", self.R.REPO])
    def create(self, title, body, labels):
        cmd = [sys.executable, str(HERE.parent / "file.py"), "issue", "--title", title, "--body", body, "--path", "tools/runner/observer_streak.py", "--creator", "alarm", "--wait"]   # no label: never `manual`
        for l in labels: cmd += ["--label", l]
        rc, out = self.run(cmd)
        m = re.search(r"/issues/(\d+)", out or "")
        return int(m[1]) if rc == 0 and m else 0
    def comment(self, n, body):
        self.run(["gh", "api", f"repos/{self.R.REPO}/issues/{n}/comments", "-f", f"body={body}"])
    def declined(self, n):
        """A trusted `declined` answer on the item and the item not updated after it."""
        import json, calendar, time
        ep = lambda t: calendar.timegm(time.strptime((t or "")[:19], "%Y-%m-%dT%H:%M:%S")) if t else 0
        rc, out = self.run(["gh", "api", f"repos/{self.R.REPO}/issues/{n}/comments?per_page=100"])
        rc2, out2 = self.run(["gh", "api", f"repos/{self.R.REPO}/issues/{n}", "--jq", ".updated_at"])
        try: cs = json.loads(out) if rc == 0 else []
        except ValueError: return False
        mine = [c for c in trusted(cs) if DECLINED.search(c.get("body") or "")]
        if not mine or rc2: return False
        return ep(out2.strip()) <= ep(max(c.get("created_at") or "" for c in mine)) + 10
    def tracked(self, k):
        import observer_route
        return bool(self.find_open(observer_route.marker(k)))
    def tell(self, to, text):
        import observer_route
        if not observer_route.is_p0(text):                            # #4827: no wake for a repeat count, a board line only
            import notes; notes.board(text); return
        self.run([sys.executable, str(HERE / "msg.py"), "send", to, "ALARM", text, "--from", "observer", "--wait"])
    def issue_state(self, n):
        import json
        rc, out = self.run(["gh", "api", f"repos/{self.R.REPO}/issues/{n}"])
        try: return json.loads(out)["state"].lower() if rc == 0 else None
        except (ValueError, KeyError, AttributeError): return None
    def find_open(self, mk):
        import json
        rc, out = self._gh("issue", "list", "--state", "open", "--search", f'"{mk}" in:title', "--json", "number,title")
        try: return next((i["number"] for i in json.loads(out or "[]") if mk in i["title"]), 0) if rc == 0 else 0
        except ValueError: return 0
