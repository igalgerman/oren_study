"""#5280: hold a task because it makes no progress, not only because it had many runs. The weekly plan still caps the total; no money or plan limit is here.
- ran / worker_ran / reviewed: two worker or fix runs in a row with no new commit, or a review point still open after two runs = the at-cap flow (STOP), even below the limits.
- extend: once per task, a task that made progress and reaches the starts limit or the token ceiling gets 50% more, one log line.
- owner-order tasks: the token ceiling only warns up to 2x its value (token_limit).
- Hits: 1 = the 50%, 2 = the planner splits what is left (run_cap.on_cap), 3 = third_hit: the orchestrator decides within 60 minutes. No step asks the owner.
- board_lines: one line per held task for the board (which limit, since when, what happens next).
State: the same .runs/<n>/model_starts.json as starts.py: np_head, np_moved, np_still, np_points, np_worked, extended (once), ext_on, owner_order, decide_by.
Run: python3 tools/runner/test_hold_rules.py"""
import math, time
import findwork, starts

EXTRA = 1.5            # the second chance: 50% more
OWNER_CEILING = 2      # owner-order: the token ceiling only warns below this multiple
DECIDE_S = 3600        # third hit: the orchestrator's time to decide
STOP = None            # runner.py sets it: stop(n, why) = run_cap.on_cap -> its stage
TELL = None            # runner.py sets it: one line to the orchestrator
LOG = print            # runner.py sets it
FRESH = ("np_still", "np_points", "np_worked", "np_moved", "ext_on", "decide_by")   # a planner release starts these again

def _say(fn, text):
    try:
        if fn: fn(text)
    except Exception: pass

# ---------- progress
def _stop(n, why):
    _say(LOG, f"[hold] #{n}: {why}")
    stage = STOP(n, why) if STOP else ""
    if stage != "skip": raise starts.LimitHit(f"#{n}: {why}")      # skip: closed, or its PR is green and reviewed (#4311)

def ran(n, head=None, moved=None, runs=None):
    """A worker or fix run ended. moved = it made a new commit; else it is read from `head` (the branch head now; '' = no branch; None = unreadable, not counted)."""
    if moved is None and head is None: return
    with starts.edit(n, runs) as d:
        if moved is None: moved = bool(head) and head != d.get("np_head")
        if head: d["np_head"] = head
        d.update(np_moved=bool(moved), np_worked=True, np_still=0 if moved else int(d.get("np_still", 0) or 0) + 1)
        still = d["np_still"]
    if still >= 2: _stop(n, "no progress: two worker or fix runs in a row with no new commit")

def worker_ran(R, n, title="", res=""):
    """The worker run of n ended: the head of its PR, else of its pushed branch. A normal end without a PR (#6430) is not counted."""
    try:
        pr = R.find_pr(n)
        if not pr and findwork.is_normal_end_without_pr(title, res): return
        if pr: head = R.head_oid_live(pr) or None
        else:
            rc, out = R.run(["git", "ls-remote", "--heads", R.REMOTE, R.branch_of(n)], cwd=R.ROOT)
            head = None if rc else (out.split() or [""])[0]
    except (Exception, SystemExit): return
    ran(n, head=head)

def reviewed(n, review, verdict="", runs=None):
    """A review asks for a fix: its open points (the blocking findings; none written = the verdict line). Counted once per work run.
    A point that is in the last three reviews stayed open through two runs in a row."""
    import severity
    points = [f["fp"] for f in severity.blockers(severity.parse_findings(review or ""))] or [" ".join((verdict or "").lower().split())[:200]]
    with starts.edit(n, runs) as d:
        if not d.get("np_worked"): return
        last = d["np_points"] = (d.get("np_points", []) + [[p for p in points if p]])[-3:]
        d["np_worked"] = False
    if len(last) == 3 and set.intersection(*map(set, last)):
        _stop(n, "no progress: the same review point is still open after two runs")

def progressed(n, d):
    """The last work run made a commit; no record (a task from before #5280): it has an open PR."""
    if d.get("np_moved") is not None: return bool(d["np_moved"])
    import run_cap
    return run_cap._has_pr(n)

# ---------- the limits
def starts_limit(d, lim): return math.ceil(lim * EXTRA) if d.get("ext_on") and lim > 0 else lim

def token_limit(d, limit): return int(limit * max(OWNER_CEILING if d.get("owner_order") else 1, EXTRA if d.get("ext_on") else 1))

def can_extend(n, d): return not d.get("extended") and not d.get("parked") and not d.get("stage") == "parked-final" and progressed(n, d)

def extend(n, d, runs=None, now=None):
    """The one second chance. True = given now (d is updated and written)."""
    if not can_extend(n, d): return False
    with starts.edit(n, runs) as cur:
        if cur is not d and cur.get("extended"): return False      # given meanwhile by another process
        given = {"extended": int(time.time() if now is None else now), "ext_on": True}
        cur.update(given); d.update(given)
    _say(LOG, f"[hold] #{n}: made progress and reached a limit: 50% more, once (#5280)")
    return True

def note_labels(n, labels, d, runs=None):
    owner = "owner-order" in (labels or ())
    if owner != bool(d.get("owner_order")):
        d["owner_order"] = owner; starts.change(n, runs, owner_order=owner)

def warn_ceiling(n, d, used, limit, runs=None):
    if d.get("ceiling_warned"): return
    d["ceiling_warned"] = True; starts.change(n, runs, ceiling_warned=True)
    _say(LOG, f"[hold] #{n}: owner order over the token ceiling ({used} of {limit}): warning only, holds at {OWNER_CEILING}x (#5280)")

# ---------- the third hit
def decision_due(body, now):
    """Whether a future Due records a decision to keep the task held."""
    import due

    dated = due.due_of(body)
    return bool(dated and now < dated[1] and due.SET_BY not in due.due_line(body))

def third_hit(n, why, now, runs=None, late=False):
    starts.change(n, runs, decide_by=int(now) + DECIDE_S)
    _say(TELL, f"LIMIT #{n}{' OVERDUE' if late else ''}: held after the planner's split ({why}). Decide within 60 minutes: "
               f"`python3 tools/runner/starts.py reset {n}` and remove blocked + parked-final, split it, or close it.")

# ---------- the board
def _limit_he(why):
    for key, he in (("no progress", "אין התקדמות"), ("token ceiling", "תקרת טוקנים"), ("model starts", "מספר הרצות"), ("at the cap", "מספר הרצות"), ("no state change", "אין שינוי מצב")):
        if key in why: return he
    return "מגבלת הרצות"

def _hhmm(t): return time.strftime("%d.%m %H:%M", time.localtime(t))

def board_lines(runs, issues):
    """One line per open, blocked task that a limit holds. issues = [{number, labels}]."""
    out = []
    for i in sorted(issues or [], key=lambda i: i.get("number") or 0):
        labels = {l.get("name") if isinstance(l, dict) else l for l in i.get("labels") or []}
        if not labels & {"blocked", "stuck", "waiting-owner"}: continue      # #6594 (no_lane.HELD without the readings)
        n = i.get("number"); d = starts._read(n, runs); stage = d.get("stage")
        if stage == "replanned" and not d.get("released"): nxt = "המתכנן מפצל את מה שנשאר"
        elif stage == "parked-final": nxt = "המתזמר מחליט" + (f" עד {_hhmm(d['decide_by'])}" if d.get("decide_by") else "")
        elif d.get("day_hold"): nxt = "המתזמר מאפס את הספירה היומית"
        else: continue
        limit = "מגבלה יומית" if d.get("day_hold") and not stage else _limit_he(str(d.get("why") or d.get("limit_why") or ""))
        since = d.get("stage_at") or d.get("parked")
        out.append(f"#{n} · מגבלה: {limit} · מאז {_hhmm(since) if since else 'לא ידוע'} · הבא: {nxt}")
    return out
