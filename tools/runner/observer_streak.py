"""#3759: a finding the AI observer repeats for 3 rounds in a row opens ONE issue with an owner role. Deterministic, no model.
A round = one trusted observer comment (the cloud feed on the ai-observer issue). A finding is matched by the issue/PR it names (first #n)
and its KIND (a written keyword rule below), never by its wording. Per item the state keeps the streak and the opened issue:
- 3 rounds in a row -> one issue (label `manual`: no lane starts it), the role told once (msg.py send).
- While that issue is open: nothing more. After it is closed: a new one only after 3 NEW rounds.
- An open issue that already carries the item's marker (title) gets no second one.
- The issue text goes through scrub (the kid's name); it holds only the finding line and the feed link, never play data.
The observer never goes to the owner questions (#899): the role is an agent role."""
import re, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
ROUNDS = 3

# kind -> keywords (first match wins), kind -> owner role. The written rule.
KINDS = [("labels", r"label|contradict|blocked by|ready-for-|in-progress|needs-"),
         ("ci", r"\bred\b|check|\bci\b|failing|verdict|not merging|merge"),
         ("cloud", r"cloud|stuck|question|no pr|lane|window"),
         ("runner", r"runner|watchdog|\block\b|\blog\b|error")]
ROLES = {"labels": "inbox", "ci": "orchestrator", "cloud": "orchestrator", "runner": "inspector", "other": "orchestrator"}

def kind(finding):
    t = re.sub(r"^OBSERVER:\s*", "", finding).split("->")[0].lower()
    return next((k for k, rx in KINDS if re.search(rx, t)), "other")

def role(k): return ROLES.get(k, "orchestrator")

def item(finding):
    """'#n|kind' (first #n of the problem part) or None when no issue/PR is named."""
    m = re.search(r"#(\d+)", re.sub(r"^OBSERVER:\s*", "", finding))
    return f"#{m[1]}|{kind(finding)}" if m else None

def marker(it): return f"[observer-streak {it}]"

def trusted(comments):
    import trust
    return [c for c in comments if isinstance(c, dict) and trust.ok(c)]

def process_round(findings, st, io, feed):
    """One observer round. st = the state dict (mutated, JSON-safe); io: create/tell/issue_state/find_open; feed = link text. -> list of new issue numbers."""
    items = {}
    for f in findings or []:
        it = item(f)
        if it and it not in items: items[it] = f
    for it in [k for k, v in st.items() if k not in items]:
        if st[it].get("issue"): st[it]["n"] = 0           # keep the open issue's memory, the streak restarts
        else: del st[it]
    made = []
    for it, f in items.items():
        e = st.setdefault(it, {"n": 0, "issue": 0})
        if e.get("issue"):
            if io.issue_state(e["issue"]) == "closed": e["issue"] = 0; e["n"] = 0   # closed: 3 NEW rounds count from here
            else: continue                                                           # open (or unreadable): nothing
        e["n"] += 1
        if e["n"] < ROUNDS: continue
        e["n"] = 0
        old = io.find_open(marker(it))
        if old: e["issue"] = old; continue
        n = open_issue(it, f, feed, io); e["issue"] = n; made.append(n)
    return made

def open_issue(it, finding, feed, io):
    import scrub
    k = it.split("|")[1]; r = role(k); num = it.split("|")[0]
    title = f"Observer finding repeated {ROUNDS} rounds: {num} ({k}) {marker(it)}"
    body = (f"The AI observer reported the same finding {ROUNDS} rounds in a row (matched by {num} and kind `{k}`, not by wording).\n\n"
            f"Seen: {finding}\n\nFeed: {feed}\n\nOwner role: **{r}** (rule: kind `{k}` -> {r}, tools/runner/observer_streak.py). "
            f"Close this issue when the problem is fixed; a new one opens only after {ROUNDS} new rounds.")
    title, body = scrub.scrub(title), scrub.scrub(body)
    n = io.create(title, body, ["manual"])
    io.tell(r, f"[observer-streak] #{n}: {num} ({k}) repeated {ROUNDS} observer rounds; you own it. {feed}")
    return n

class LiveIO:
    """Real gh / msg.py. Filing goes through tools/file.py (duplicate check, labels); the title marker is the exact-problem key."""
    def __init__(self, run=None):
        import runner as R
        self.R = R; self.run = run or R.run
    def _gh(self, *a):
        return self.run(["gh", *a, "--repo", self.R.REPO])
    def create(self, title, body, labels):
        cmd = [sys.executable, str(HERE.parent / "file.py"), "issue", "--title", title, "--body", body, "--path", "tools/runner/observer_streak.py"]
        for l in labels: cmd += ["--label", l]
        rc, out = self.run(cmd)
        m = re.search(r"/issues/(\d+)", out or "")
        return int(m[1]) if rc == 0 and m else 0
    def tell(self, to, text):
        self.run([sys.executable, str(HERE / "msg.py"), "send", to, "ALARM", text, "--from", "observer"])
    def issue_state(self, n):
        import json
        rc, out = self._gh("issue", "view", str(n), "--json", "state")
        try: return json.loads(out)["state"].lower() if rc == 0 else None
        except (ValueError, KeyError, AttributeError): return None
    def find_open(self, mk):
        import json
        rc, out = self._gh("issue", "list", "--state", "open", "--search", f'"{mk}" in:title', "--json", "number,title")
        try: return next((i["number"] for i in json.loads(out or "[]") if mk in i["title"]), 0) if rc == 0 else 0
        except ValueError: return 0
