"""#4485 Build 2b: task hygiene at intake (stage 1) and before a worker starts (stage 2). Owner decisions of 16 Dec 2026 (epic #4342): rules 10, 12, 21, 30, 37 and "no tiny tasks".
A script, zero tokens; the AI parts (the proposer and the Opus reviewer) stay in groom.py, which this module only feeds (its night queue). Never raises into the caller.
Stage 1 (`intake`, called by tools/file.py for every new issue):
  rule 10  a new task says in one line what goes wrong if it is never done (`If never done: ...`); no line = not opened.
  rule 21  the check also looks at CLOSED tasks: a near-same closed task refuses (reopen it instead); a near-same open one is a hint.
  no tiny tasks: fewer than 2 Acceptance points and under 40 words = not opened (add it to an open task's checklist, or batch it).
  also: tidies the title and text, sets a priority when none is given, and writes the card (rule 37).
  Limits: a money, privacy, secret or kid-safety task (hands-off) and the owner's own task are NEVER refused: they open, with a hint. An alarm text always opens.
Stage 2 (`prestart`, `refuse` = the hook of hygiene_hooks.refuse at a pick):
  rule 12  a light check (already done, duplicate, gone: start_gate.questions). It NEVER closes a task. A hit, a big task (effort high), an old task (60 days) or a doubtful one
           (its surroundings changed) is queued for the groomer's two-AI full check; the pick waits for it 30 minutes at most (only while the groomer is on).
  rule 30  P3 + effort high/xhigh: shrink it or shelve it before a worker starts: queued for the groomer with that reason. The owner's task: he is asked first (the groomer turns a
           shelf or split of his task into a question); money, privacy, secrets and kid-safety: looked at only, never shelved.
  `prepare` = "stage 2 also updates the task text": the card's lines are refreshed just before the worker starts (only a changed line writes).
Rule 37 the card: `<!-- card -->` ... `<!-- /card -->` at the end of the body, five short lines (Wrong, Done when, Related, Files, Tried), CARD_MAX characters in all.
Switches: `intake-rules` and `prestart-rules` (off | log | on), both land `log`: nothing is refused, held or written; the would-be is reported. Off = exactly as before."""
import difflib, hashlib, json, os, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hygiene_flags as HF
import task_class as TC
import start_gate as SG

CARD_MAX, FIELD_MAX = 900, 150
OPEN, CLOSE = "<!-- card -->", "<!-- /card -->"
FIELDS = (("wrong", "Wrong"), ("done", "Done when"), ("related", "Related"), ("files", "Files"), ("tried", "Tried"))
TINY_POINTS, TINY_WORDS = 2, 40
SIMILAR = 0.8                          # title likeness (0..1) from which a task counts as "near-same"
OLD_S, BIG_BODY = 60 * 86400, 6000
HOLD_S = 1800                          # a pick waits for the groomer 30 minutes at most
STATE, LOG = "prestart_rules.json", "prestart_rules_log.jsonl"
PRIOS = ("P0", "P1", "P2", "P3")
SHELF = "someday"
ALARM_CREATORS = ("alarm", "health", "main-red", "canary")      # an alarm text must always reach the board
NEVER = re.compile(r"^[ \t]*(?:[-*][ \t]+)?(?:\*\*)?(?:if never done|never done|if we never do this|what goes wrong if (?:it is )?never done)(?:\*\*)?[ \t]*:(?:\*\*)?[ \t]*(\S[^\n]{9,})", re.I | re.M)
PLACEHOLDER = re.compile(r"^(?:n/?a|none|nothing|tbd|todo|unknown|\?+|-+)\.?$", re.I)
CARD = re.compile(re.escape(OPEN) + r".*?" + re.escape(CLOSE), re.S)
IO = {}                                # tests inject: runs, gh, facts, root

def mode_intake(): return HF.state("intake-rules")
def mode_prestart(): return HF.state("prestart-rules")
def _names(labels): return sorted({(l.get("name") if isinstance(l, dict) else l) for l in labels or [] if l})
def _runs():
    if IO.get("runs"): return Path(IO["runs"])
    R = sys.modules.get("runner")      # #5283: never import the runner just to find the run folder
    return R.RUNS if R else Path(os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs")
def _read(p, default):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError): return default
def _write(p, d):
    try: Path(p).parent.mkdir(parents=True, exist_ok=True); Path(p).write_text(json.dumps(d), encoding="utf-8")
    except OSError: pass
def _clip(s, n=FIELD_MAX):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"
def _norm(t): return re.sub(r"[^a-z0-9\u0590-\u05ff]+", " ", str(t).lower()).strip()

# ---------- stage 1: the checks (pure) ----------
def strip_card(body): return CARD.sub("", body or "").rstrip()

def never_line(body):
    """The one 'what goes wrong if it is never done' line, or None (a placeholder like `n/a` is no line)."""
    for m in NEVER.finditer(strip_card(body)):
        v = m.group(1).strip()
        if not PLACEHOLDER.match(v): return v
    return None

def is_tiny(title, body):
    """Rule 'no tiny tasks': fewer than 2 Acceptance points and under 40 words."""
    import skeptic
    b = strip_card(body)
    return len(skeptic.points(b)) < TINY_POINTS and len(b.split()) < TINY_WORDS

def similar(title, pool, cut=SIMILAR):
    """Rule 21: tasks of the pool (open AND closed: dicts with number, title, state) whose title is near-same as ours, closest first."""
    t, out = _norm(title), []
    for i in pool or []:
        try: r = difflib.SequenceMatcher(None, t, _norm(i.get("title"))).ratio()
        except Exception: continue
        if r >= cut: out.append((r, i))
    return [i for _, i in sorted(out, key=lambda x: -x[0])]

def priority_for(title, labels):
    """-> the P label to add (a list of 0 or 1). No P label given: bug / crash / red main = P1, polish / cosmetic = P3, else P2."""
    names = set(_names(labels))
    if names & set(PRIOS): return []
    t = str(title or "").lower()
    if names & {"bug", "main-red", "creator:main-red"} or re.match(r"(?:crash|broken|fails?\b)", t): return ["P1"]
    if names & {"polish", "creator:polish"} or re.match(r"(?:polish|cosmetic|nit)\b", t): return ["P3"]
    return ["P2"]

def fix_text(title, body):
    """The task text tidied: one-space title with no trailing dot, no trailing blanks, at most one empty line in a row. Words are never changed."""
    t = " ".join(str(title or "").split()).rstrip(".").strip() or str(title or "")
    b = "\n".join(l.rstrip() for l in str(body or "").replace("\r\n", "\n").split("\n"))
    b = re.sub(r"\n{3,}", "\n\n", b).strip()
    return t, (b + "\n") if b else ""

MEASURED = re.compile(r"^[ \t>]*(?:[-*][ \t]+)?(?:\*\*)?(?:measured|evidence)(?:\*\*)?[ \t]*:(?:\*\*)?[^\n]*\d", re.I | re.M)
GOAL_CHILD = re.compile(r"^Goal: #\d+\s*\nRole: ", re.M)   # a child of an owner goal (goal.py split_plan writes these two lines; the goal itself is the owner's)
MEASURED_FREE = {"owner-order", "owner-reported", "owner-now", "owner", "keep-owner", "P0", "main-red", "followup", "goal", "needs-triage"}   # goal: the split of an owner goal (goal.py)
MEASURED_WHY = ("refused, nothing filed: an agent files a factory issue only with a measured problem (owner, #4788): add a line "
                "`Measured: <a rate, a count, a failing run, or a #issue / PR / run reference>` (#4916; switch: hygiene flag `measured`)")

def measured_refusal(labels, creator, body, title=""):
    """#4916: '' = may be filed; else the one-line refusal. Only creator `agent` in area:factory is checked; owner / P0 / main-red / followup / goal (and a goal child: `Goal: #n` + `Role:` lines) /
    needs-triage (the Dot's add_task: the inbox triages it) labels, every machine creator (alarm, health, canary, ...), the owner's and hands-off tasks
    always pass. Flag `measured` off = always ''. A fault in the check itself passes, with a line on stderr."""
    try:
        if creator != "agent" or not HF.on("measured"): return ""
        names = set(_names(labels))
        if "area:factory" not in names or names & MEASURED_FREE or MEASURED.search(strip_card(body)) or GOAL_CHILD.search(body or ""): return ""
        if TC.classify({"title": title, "body": body, "labels": sorted(names)}) in ("hands-off", "owner"): return ""
        return MEASURED_WHY
    except Exception as e:
        print(f"measured check failed ({e!r}): filed without it (#4916)", file=sys.stderr); return ""

# ---------- the card (rule 37) ----------
def build_card(body, pool=()):
    """The five lines from the task text (a first card). Related names the issues the text names, with their state when the pool knows it."""
    import skeptic, world_map as WM
    b = strip_card(body)
    state = {i.get("number"): str(i.get("state") or "").lower() for i in pool or []}
    para = next((p.strip() for p in re.split(r"\n\s*\n", b) if p.strip() and not p.lstrip().startswith(("#", "Blocked by", "<!--")) and not NEVER.match(p.strip())), "")
    wrong = _clip(" ".join(para.split("\n")))
    points = [re.sub(r"^\s*(?:-|\*|\d+[.)])\s*(?:\[[ xX]\]\s*)?", "", p) for p in skeptic.points(b)]
    rel = [f"#{n}" + (f" ({state[n]})" if state.get(n) else "") for n in WM.refs(b)[:8]]
    files = WM.files_named(b)[:6]
    return _render({"wrong": wrong or "see the text", "done": " | ".join(points[:3]) or "see the text", "related": ", ".join(rel) or "none", "files": ", ".join(files) or "none", "tried": "none yet"})

def _render(d):
    lines = [OPEN, "**Card** (kept short; the factory updates it)"] + [f"{lab}: {_clip(d.get(k))}" for k, lab in FIELDS] + [CLOSE]
    text = "\n".join(lines)
    if len(text) > CARD_MAX:               # last resort: shorten every field evenly (the markers and labels are fixed)
        room = max(20, (CARD_MAX - 120) // len(FIELDS))
        text = "\n".join([OPEN, "**Card** (kept short; the factory updates it)"] + [f"{lab}: {_clip(d.get(k), room)}" for k, lab in FIELDS] + [CLOSE])
    return text[:CARD_MAX - len(CLOSE) - 1].rstrip() + "\n" + CLOSE if len(text) > CARD_MAX else text

def card_of(body):
    m = CARD.search(body or ""); return m.group(0) if m else ""

def _parse(card):
    out = {}
    for k, lab in FIELDS:
        m = re.search(rf"^{re.escape(lab)}: (.*)$", card or "", re.M)
        if m: out[k] = m.group(1)
    return out

def with_card(body, pool=()):
    """Opening: the body with its card (written once; an existing card is left as it is)."""
    if card_of(body): return body
    return body.rstrip() + "\n\n" + build_card(body, pool) + "\n"

def update_card(body, **new):
    """Change only the named lines of the card (wrong, done, related, files, tried; related and files may be lists). Text outside the card is untouched."""
    cur = _parse(card_of(body)) or _parse(build_card(body))
    for k, v in new.items():
        if k in dict(FIELDS) and v is not None:
            cur[k] = ", ".join(f"#{x}" if isinstance(x, int) else str(x) for x in v) if isinstance(v, (list, tuple)) else str(v)
    card = _render(cur)
    return CARD.sub(lambda _m: card, body, count=1) if card_of(body) else body.rstrip() + "\n\n" + card + "\n"

# ---------- stage 1 ----------
def intake(title, body, labels, creator, pool, *, mode="on"):
    """-> {ok, reason, would_refuse, title, body, add_labels, hints}. mode off: untouched. log: the verdict is reported (would_refuse), nothing changes. on: refuses, writes the card.
    A hands-off (money, privacy, secret, kid-safety) or owner task is never refused: it opens with a hint (the limits of the epic)."""
    res = {"ok": True, "reason": "", "would_refuse": False, "title": title, "body": body, "add_labels": [], "hints": []}
    try:
        if mode == "off" or creator in ALARM_CREATORS: return res
        labs = [*_names(labels), *([f"creator:{creator}"] if creator and not any(str(l).startswith("creator:") for l in _names(labels)) else [])]
        group = TC.classify({"title": title, "body": body, "labels": labs})
        t2, b2 = fix_text(title, body)
        why, hints = [], []
        if never_line(b2) is None: why.append("no `If never done: <what goes wrong if this is never done>` line (rule 10)")
        if is_tiny(t2, b2): why.append(f"a tiny task (under {TINY_POINTS} Acceptance points and {TINY_WORDS} words): add it to the checklist of an open task on the same subject, or batch it (/batch)")
        near = similar(t2, pool)
        closed = [i for i in near if str(i.get("state") or "").upper() == "CLOSED"]
        if closed: why.append(f"near-same as closed #{closed[0]['number']} ({_clip(closed[0].get('title'), 60)}): reopen it with a comment instead of opening a new task (rule 21)")
        hints += [f"near-same open task #{i['number']}" for i in near if str(i.get("state") or "").upper() != "CLOSED"][:2]
        protected = group in ("hands-off", "owner")
        if why and protected:
            hints += [f"{w} (not refused: {group} task)" for w in why]; why = []
        res["would_refuse"] = bool(why); res["hints"] = hints
        if why: res["reason"] = "task not opened: " + "; ".join(why)
        if mode == "log": return res
        if why: res["ok"] = False; return res
        res["title"], res["body"] = t2, with_card(b2, pool)
        res["add_labels"] = priority_for(t2, labs)
    except Exception as e:
        res.update({"ok": True, "would_refuse": False, "reason": "", "hints": [f"hygiene check failed ({e!r}): opened as today"]})
    return res

# ---------- stage 2 ----------
def prestart(issue, group, f, now, mode="on"):
    """-> {action, why}: start | full-check | shrink-or-shelve | ask-owner. NEVER a close: a hit goes to the groomer's two-AI check."""
    stay = {"action": "start", "why": ""}
    try:
        if mode == "off": return stay
        labs = set(_names(issue.get("labels")))
        if labs & {SHELF, "in-progress"}: return stay
        q = SG.questions(f or {})
        if q["q"] == 2: return stay                                              # an open PR: a resume
        if q["result"] == "NOT-NEEDED": return {"action": "full-check", "why": f"rule 12: light check: {q['evidence']}"}
        high = bool(labs & {"effort:high", "effort:xhigh"})
        if "P3" in labs and high:
            if group == "owner": return {"action": "ask-owner", "why": "rule 30: P3 with high effort, the owner's task: ask him before it is made smaller"}
            if group == "hands-off": return {"action": "full-check", "why": "rule 30: P3 with high effort, money/privacy/secret/kid-safety: look only, never shelve"}
            return {"action": "shrink-or-shelve", "why": "rule 30: P3 with high effort: shrink it or shelve it before a worker starts"}
        created = _ep(issue.get("createdAt"))
        if high or len(issue.get("body") or "") > BIG_BODY: return {"action": "full-check", "why": "big task (high effort or a long text): the two-AI check first"}
        if created and now - created > OLD_S: return {"action": "full-check", "why": "old task (over 60 days): the two-AI check first"}
        if q.get("recheck") or (f or {}).get("fp_changed"): return {"action": "full-check", "why": "doubtful: what it depends on changed since the last look"}
    except Exception: pass
    return stay

def _ep(s):
    try: return __import__("world_map")._ep(s)
    except Exception: return 0

CTX = {}
def begin_pass(issues, now=None, runs=None, cache=None):
    CTX.clear()
    try: CTX.update({"now": time.time() if now is None else now, "runs": Path(runs) if runs else _runs(), "issues": {i["number"]: i for i in issues or [] if isinstance(i, dict) and "number" in i}, "cache": cache})
    except Exception: CTX.clear()

def _fp(issue): return hashlib.sha1(json.dumps([issue.get("title"), issue.get("body"), _names(issue.get("labels"))], sort_keys=True).encode()).hexdigest()[:16]

def _facts(n, issue):
    if "facts" in IO: return IO["facts"](n, issue)
    import world_map as WM, ghcache, hygiene_hooks as HH
    c = CTX.get("cache") or ghcache.load() or {}
    f = {"state": "open"}
    prs = WM.all_prs(c)
    f["merged_fix"] = sorted(p.get("number") for _, p in prs if (p.get("mergedAt") or p.get("state") == "MERGED") and n in HH._fixes(p))
    f["open_pr"] = any(p.get("state") == "OPEN" and WM._pr_issue(p) == n for _, p in prs)
    try:
        root = Path(HH._io("root")()); cited = {}
        for p, _ in SG.cited_lines(issue.get("body")):
            if "/" in p and (root / p.split("/")[0]).is_dir(): cited[p] = (root / p).exists()
        f["cited"] = cited
    except Exception: pass
    return f

def _log(kind, n, **kw):
    try:
        with open(CTX["runs"] / LOG, "a", encoding="utf-8") as fh: fh.write(json.dumps({"ts": CTX["now"], "kind": kind, "issue": n, **kw}) + "\n")
    except Exception: pass

def refuse(n, now=None):
    """The pick hook. True = the pick waits for the groomer (30 minutes at most, only while the groomer is on). Otherwise False (and always False on any error: starts as today).
    on: queues the task for the groomer once per text (its fingerprint). log: the would-be goes to the log only. off: nothing."""
    try:
        m = mode_prestart()
        if m == "off" or not CTX: return False
        now = CTX["now"] if now is None else now; runs = CTX["runs"]; issue = CTX["issues"].get(n)
        if not issue: return False
        import groom as G
        st = _read(runs / STATE, {}); rec = st.get(str(n)); fp = _fp(issue)
        if rec and rec.get("fp") == fp:                                           # decided before for this very text
            if m != "on" or rec.get("action") == "start": return False
            return bool(G.mode() != "off" and str(n) in (_read(runs / G.STATE, {}).get("queue") or {}) and now < rec["ts"] + HOLD_S)
        group = TC.classify({**issue, "labels": _names(issue.get("labels"))})
        a = prestart(issue, group, _facts(n, issue), now, mode=m)
        if m == "on" and a["action"] == "start" and group != "hands-off":          # "stage 2 also updates the task text": the card lines, once per text
            new = prepare(n, issue, _changes(issue))
            if new: issue = {**issue, "body": new}; CTX["issues"][n] = issue; fp = _fp(issue)
        st[str(n)] = {"fp": fp, "ts": now, "action": a["action"], "why": a["why"]}; _write(runs / STATE, st)
        if a["action"] == "start": return False
        if m != "on": _log("would-" + a["action"], n, why=a["why"], group=group); return False
        gst = _read(runs / G.STATE, {}); gst.setdefault("queue", {}).setdefault(str(n), {"ts": now, "why": a["why"] + f" [{group}]"}); _write(runs / G.STATE, gst)
        _log(a["action"], n, why=a["why"], group=group)
        return G.mode() != "off"
    except Exception: return False

def _changes(issue):
    """The card lines that can have changed since the opening: Related (the issues the text names) and Tried (failed worker attempts read from the comments)."""
    import world_map as WM
    out = {"related": [f"#{k}" for k in WM.refs(strip_card(issue.get("body")), issue.get("number"))[:8]] or "none"}
    failed = sum(1 for c in issue.get("comments") or [] if isinstance(c, dict) and re.search(r"^RESULT: STUCK", str(c.get("body") or ""), re.M))
    if failed: out["tried"] = f"{failed} worker attempt(s) ended STUCK (see the comments)"
    return out

def prepare(n, issue, changes, gh=None):
    """'Stage 2 also updates the task text': the card's changed lines are written to the issue just before the worker starts. -> the new body, or None (nothing changed or the edit failed)."""
    try:
        old = issue.get("body") or ""
        new = update_card(old, **changes) if (card_of(old) or changes) else with_card(old)
        if new == old: return None
        if gh is None:
            gh = IO.get("gh")
            if gh is None:
                import runner as R; gh = R.gh
        r = gh("issue", "edit", str(n), "--body-file", "-", input=new)
        rc = r[0] if isinstance(r, tuple) else r
        return new if not rc else None
    except Exception: return None
