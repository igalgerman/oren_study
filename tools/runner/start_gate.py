"""#4344 part 2C (design section 6): the start gate. A PURE module: every answer is a function of timestamps and facts handed in (no gh, no model, no clock of its own,
no owner channel). The runner's start-refusal list asks it through hygiene_hooks.py; an error, a slow check (over 2 s) or an unreadable fact means: the task starts as today.
- hold(): by the CLOCK only. A new issue waits for its skeptic line at most 5 minutes; a flagged ordinary factory task waits for the groomer at most 30 minutes, and only when
  the groomer is live (flag `flag-holds`, off until Build 3). Never held: the owner's own tasks, careful and hands-off tasks, P0, `express`, `bug`, red main, the canary.
  No hold while startable work is under 2 per lane. With the skeptic and the watchdog both dead every hold still ends on time (the end is created + 5 min).
- questions(): the six questions of section 6.2 at a pick, from facts. decide_pick(): NOT-NEEDED closes an ORDINARY factory task by script on questions 1, 3, 4, 5 only;
  a careful or an owner's task is never closed here, a hands-off task is not touched. A skip is not a start and files no diagnosis. A reopened or `NEEDED:` task is never closed again.
- worker_result(): `RESULT: NOT-NEEDED <evidence>` (the evidence line is verified by script) and `RESULT: NEEDS-UPDATE <point> <evidence>` (a wait of at most 60 minutes, once per task).
- picks accounting: over 15 percent of a day's picks stopped = the check goes log-only for 7 days and ONE alarm.
Switch: flag `start-gate` (off | log | on); lands `log` (nothing is held or closed, the would-be is logged)."""
import re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import task_class as TC

HOLD_NEW_S, HOLD_FLAG_S, NEEDS_UPDATE_S = 300, 1800, 3600
PICK_BUDGET_S = 2.0
STOP_SHARE, STOP_MIN, FORCED_LOG_S = 0.15, 10, 7 * 86400
MIN_STARTABLE_PER_LANE = 2
SCRIPT_CLOSE_Q = (1, 3, 4, 5)                  # the questions a script may close an ordinary factory task on
FILE_LINE = re.compile(r"(?<![\w/.-])((?:[\w.-]+/)*[\w.-]+\.[A-Za-z0-9]+):(\d+)\b")
NEEDED = re.compile(r"^\s*NEEDED:", re.M)

# ---------- the clock holds ----------
def hold(issue, now, *, line=None, startable=None, lanes=1, skeptic_on=False, groomer_live=False, group=None, created=None):
    """-> {"held": bool, "why": str, "until": epoch or None}. issue: {labels, ...}; created = its creation epoch; line = the skeptic's newest line {ts, result} or None.
    The hold's end never depends on the skeptic or the watchdog being alive: it is `created + 300 s` and `flag time + 1800 s`."""
    free = {"held": False, "why": "", "until": None}
    try:
        group = group or TC.classify(issue)
        if group != "ordinary" or TC.never_held(issue): return free
        if startable is not None and startable < MIN_STARTABLE_PER_LANE * max(1, int(lanes or 1)): return free      # nothing idles for a hold
        if skeptic_on and not line and created:
            until = created + HOLD_NEW_S
            if now < until: return {"held": True, "why": "waits for its skeptic line (5 min at most)", "until": until}
        if groomer_live and line and line.get("result") == "FLAG" and line.get("ts"):
            until = line["ts"] + HOLD_FLAG_S
            if now < until: __import__("hygiene_flags").acted("flag-holds", key=line["ts"]); return {"held": True, "why": "flagged: waits for the groomer (30 min at most)", "until": until}
    except Exception: return free
    return free

# ---------- the six questions at a pick ----------
def cited_lines(text):
    """-> [(path, line)] cited as path:line (a cited line points at existing code; a new file is cited without a line)."""
    return sorted(set((m[1], int(m[2])) for m in FILE_LINE.finditer(text or "")))

def questions(facts):
    """Pure. facts = {state, merged_fix [PR numbers], open_pr bool, still_true True|False|None, cited {path: exists bool}, batch [(n, "open"|"closed")] or None, fp_changed bool}.
    -> {"result": "RUN"|"NOT-NEEDED", "q": 1..6 or 0, "evidence": str, "recheck": bool}. The first NOT-NEEDED wins; an open PR is a resume (RUN); anything unreadable is RUN."""
    f = facts or {}; rc = bool(f.get("fp_changed"))
    if str(f.get("state", "open")).lower() == "closed": return {"result": "NOT-NEEDED", "q": 1, "evidence": "the issue is already closed", "recheck": rc}
    if f.get("merged_fix"): return {"result": "NOT-NEEDED", "q": 1, "evidence": f"PR #{f['merged_fix'][0]} is merged and fixes it", "recheck": rc}
    if f.get("open_pr"): return {"result": "RUN", "q": 2, "evidence": "an open PR exists: a resume", "recheck": rc}
    if f.get("still_true") is False: return {"result": "NOT-NEEDED", "q": 3, "evidence": "the creator's still-true check says the condition is gone", "recheck": rc}
    cited = f.get("cited") or {}
    if cited and all(v is False for v in cited.values()): return {"result": "NOT-NEEDED", "q": 4, "evidence": "every cited file is gone from main: " + ", ".join(sorted(cited)[:3]), "recheck": rc}
    b = f.get("batch")
    if b is not None and b and all(s == "closed" for _, s in b): return {"result": "NOT-NEEDED", "q": 5, "evidence": "no member of the batch is open", "recheck": rc}
    return {"result": "RUN", "q": 6 if rc else 0, "evidence": "", "recheck": rc}

def decide_pick(group, mode, answer, *, reopened=False, needed_line=False, immune=False):
    """-> {"action": "start"|"close"|"would-close", "q", "evidence"}. Only an ORDINARY factory task is closed, only on questions 1, 3, 4, 5, never after a reopen or a `NEEDED:`
    line or an undo (it can flip once). mode off or any doubt = start as today; mode log = the would-be only."""
    start = {"action": "start", "q": answer.get("q", 0), "evidence": answer.get("evidence", "")}
    if mode == "off" or answer.get("result") != "NOT-NEEDED": return start
    if group != "ordinary" or answer.get("q") not in SCRIPT_CLOSE_Q or reopened or needed_line or immune: return start
    return {**start, "action": "close" if mode == "on" else "would-close"}

def close_text(q, evidence, issue):
    return (f"Runner (start gate, #4344): not needed, closed as not planned by script on question {q}: {evidence}. "
            f"Undo: reopen this issue, or comment `NEEDED: <evidence dated after this close>`; it is then never closed by script again.")

# ---------- the worker's own step 0 ----------
STEP0 = ("Step 0 (before any code, no new run): answer three questions with evidence. (1) Is the problem still there on main? Name the file and line, or the test, that shows it. "
         "(2) Is the same thing already done, or in an open PR? Name it. (3) Can the Acceptance list be built as written? Do the files exist, and does any point need a proof you cannot give? "
         "If it is already done or gone, post `RESULT: NOT-NEEDED <evidence: a merged PR #n, a commit <sha>, or path:line>` and stop. If a point is stale or cannot be built as written, post "
         "`RESULT: NEEDS-UPDATE <point> <evidence>` and stop (once per task). If only part is stale, build the rest and write `SCOPE: skipped <point> because <evidence>` in the PR body; "
         "the reviewer treats that point as met.")
SCOPE_REVIEW = "A point the PR body marks `SCOPE: skipped <point> because <evidence>` is met if the evidence holds: do not fix it."

RESULT_NN = re.compile(r"^RESULT:\s*NOT-NEEDED\b\s*(.*)$", re.I)
RESULT_NU = re.compile(r"^RESULT:\s*NEEDS-UPDATE\b\s*(.*)$", re.I)

def parse_result(res):
    """-> ("not-needed"|"needs-update", text) from the worker's RESULT line, or (None, "")."""
    for l in (res or "").splitlines():
        l = l.strip()
        for kind, rx in (("not-needed", RESULT_NN), ("needs-update", RESULT_NU)):
            m = rx.match(l)
            if m: return kind, m.group(1).strip()
    return None, ""

def verify_evidence(text, checks):
    """The evidence line of a NOT-NEEDED is verified by SCRIPT before any close. checks = {"merged": fn(n)->bool|None, "commit": fn(sha)->bool|None, "file_line": fn(path, line)->bool|None}.
    -> (ok, what verified). A false, missing or unreadable (None) line is not ok."""
    t = text or ""
    for m in re.finditer(r"(?:PR\s*)?#(\d+)", t):
        if (checks.get("merged") or (lambda n: None))(int(m.group(1))): return True, f"PR #{m.group(1)} merged"
    for m in re.finditer(r"\b(?:commit\s+)?([0-9a-f]{7,40})\b", t):
        if "commit" in t.lower() and (checks.get("commit") or (lambda s: None))(m.group(1)): return True, f"commit {m.group(1)[:10]}"
    for p, ln in cited_lines(t):
        if (checks.get("file_line") or (lambda a, b: None))(p, ln): return True, f"{p}:{ln}"
    return False, "no evidence in the line could be verified"

def needs_update_may_wait(state, n):
    """Once per task: the first NEEDS-UPDATE waits for a text fix; a second one is today's STUCK path."""
    return not (state or {}).get(str(n))

def needs_update_hold(rec, now, fp_now=None):
    """-> (held, stuck_now). rec = {at, fp, sent}. Held while under 60 minutes and the text is unchanged; at 60 minutes the hold ends (today's STUCK path: ONE orchestrator line, once)."""
    if not rec: return False, False
    if fp_now and rec.get("fp") and fp_now != rec["fp"]: return False, False          # the text was fixed: ready again
    if now - rec.get("at", 0) < NEEDS_UPDATE_S: return True, False
    return False, not rec.get("sent")

# ---------- picks accounting: over 15 percent stopped = log-only ----------
def record_pick(st, day, n, stopped):
    """One pick per issue per day (a held issue is asked every pass: it is still ONE pick). A stop in the day wins. -> (picks, stopped) of the day."""
    seen = st.setdefault("days", {}).setdefault(day, {"seen": {}})["seen"]
    seen[str(n)] = bool(seen.get(str(n))) or bool(stopped)
    for old in sorted(st["days"])[:-8]: st["days"].pop(old)
    return len(seen), sum(seen.values())

def runs_away(st, day):
    seen = ((st.get("days") or {}).get(day) or {}).get("seen") or {}
    return len(seen) >= STOP_MIN and sum(seen.values()) / len(seen) > STOP_SHARE

def effective_mode(mode, st, now):
    """A forced log-only (the check ran away) holds for 7 days; off stays off."""
    return "log" if mode == "on" and now < (st or {}).get("forced_log_until", 0) else mode
