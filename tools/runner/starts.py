"""#1259: hard limit on model starts per issue, across every restart path, kept on disk (survives a runner restart).

Every model start for an issue (cloud launch, a message sent to its cloud session, a local claude window) calls take().
The count lives in .runs/<n>/model_starts.json; a new run, a watchdog restart, an auto-resume or a hand --cloud-review
all add to the same count (a per-head count alone is not enough: the head moves every fix round).
#4957: a day rule on top: more than day_start_limit (5) real model starts of one task in one Israel day = no start, blocked + manual, one alarm line; and a wait throttle (note_wait / throttled), #5329: at most 2 no-model waits an hour.
#5279: the steps of an open PR (PR_STEPS: resolve, review, approver, test) are never refused by the run cap, the day limit, a park or the token
ceiling. Their own brake: the same step on the same head starts at most STEP_MAX (2) times, then ON_STEP (the task is blocked, one line).
#5280: once, a task that made progress gets 50% more (hold_rules.extend).
#5575: a refused WORK start (worker, fix round, send) is remembered (work_refused = the PR head): while the limit still refuses it, auto_resume does not
take the hold off for a resolve or review step again (no park / release loop); a merge of another, newer reviewed head still goes on.
A park the orchestrator confirmed (`python3 tools/runner/starts.py confirm <n>`) is never released by script; `reset <n>` ends it.
Every read-change-write of model_starts.json, also from hold_rules.py and run_cap.py, goes through edit() / change(): one step under starts-<n>.lock (#5692).
At the limit: no start, the issue is parked (blocked + manual, so no restart path takes it again) and ONE alarm goes out.
Config: model_start_limit in config.toml (0 = off). After a look by hand: `python3 tools/runner/starts.py reset <n>`.
"""
from __future__ import annotations
import contextlib, json, os, re, sys, threading, time
from pathlib import Path
import atomic_io as AW
import localcfg   # #1837: config.toml + the owner's config.local.toml
from runner_lock import FileLock
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from shapes import GovernorState

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")      # same as runner.py / remote.py
DEFAULT_LIMIT = 6      # #3674: cap 6 agent runs per task (was 10)
PR_STEPS = ("resolve-", "review", "approver-", "test-")   # #5279: the steps of an open PR: never counted (#4311, #4032), never refused by a limit, braked per head
FREE = ("plan-",)          # #4311: a planner run is logged, never counted (a park and the token ceiling still hold)
STEP_MAX = 2               # #5279: starts of one PR step on one head
HEAD_OF = None             # runner.py sets it: head_of(n, what) -> the head sha of the PR the step works on ('' = unknown: no brake)
ON_STEP = None             # runner.py sets it: on_step(n, step, head, first) blocks the task; first = tell the orchestrator (once per step and head)
_RUN = threading.local()

@contextlib.contextmanager
def for_pr(pr, repo=None):
    """#5885: the starts of this thread inside the block are for PR `pr` (in `repo`; None = the thread's PR repo): HEAD_OF reads that PR's head,
    never the issue's default PR's (an issue may have two open PRs). pr None = no PR named: as outside the block."""
    prev = run_pr()
    if pr: _RUN.pr = (int(pr), repo)
    try: yield
    finally: _RUN.pr = prev

def run_pr():
    """(pr, repo) of the for_pr block this thread is in, else (None, None)."""
    return getattr(_RUN, "pr", (None, None))

def step_head(R, n, what):
    """#5279 (HEAD_OF; R = the runner module): the head of the PR a resolve / review / approver / test start works on ('' = unreadable)."""
    if os.environ.get("OREN_TEST") == "1": return ""      # a test never reads GitHub for this
    named, repo = run_pr()                                 # #5885: the PR the run is for, before the issue's default PR
    try: pr = step_pr(what) or named or R.find_pr(n)              # #5857: else the PR the step name carries
    except SystemExit: return ""
    import repos
    with repos.in_repo(repo or repos.pr_repo()):
        return R.head_oid(pr) if pr else ""                # unreadable: '' = no brake, never another PR's head

def limit() -> int:
    """The cap of agent runs per task: config model_start_limit (6), tightened by the governor when over pace (#3674: governor.json run_cap, <= 3 h old)."""
    base = base_limit()
    if base <= 0: return base
    g = governor(RUNS)
    return min(base, int(g["run_cap"])) if int(g.get("run_cap") or 0) > 0 else base

def base_limit():
    """The configured cap, never the governor's tightened one (the watchdog park uses it: a tighter cap holds new runs only, #3674)."""
    try: cfg = localcfg.load(HERE)
    except (OSError, ValueError): cfg = {}
    try: return int(cfg.get("model_start_limit", DEFAULT_LIMIT))
    except (TypeError, ValueError): return DEFAULT_LIMIT

def governor(runs=None) -> GovernorState:
    """The last governor decision (governor.json) when it is under 3 h old, else {}."""
    try:
        g = json.loads((Path(runs or RUNS) / "governor.json").read_text(encoding="utf-8"))
        if time.time() - float(g.get("at") or time.time()) < 3 * 3600: return g
    except (OSError, ValueError, TypeError, AttributeError): pass
    return {}

ON_LIMIT = None     # runner.py sets it: on_limit(n, count, what) parks the issue and sends the one alarm

class LimitHit(Exception):
    """The issue reached its model start limit: nothing was started, the issue is parked."""

def _file(n, runs=None): return Path(runs or RUNS) / str(n) / "model_starts.json"

def _read(n, runs=None):
    try: d = json.loads(_file(n, runs).read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    return d if isinstance(d, dict) else {}

def _write(n, d, runs=None):
    f = _file(n, runs); f.parent.mkdir(parents=True, exist_ok=True)
    AW.write_text(f, json.dumps(d))

@contextlib.contextmanager
def edit(n, runs=None):
    """#5692: `with edit(n) as d:` = one read-change-write of the start record of n under starts-<n>.lock; d is written when it changed, not when the block raises.
    An edit inside an edit of the same thread gets the same d (the lock is not reentrant). Keep GitHub writes, ON_LIMIT, ON_DAY and ON_STEP outside the block."""
    open_ = _RUN.__dict__.setdefault("open", {}); key = (str(runs or RUNS), str(n))
    if key in open_: yield open_[key]; return
    with FileLock(f"starts-{n}", wait=True, runs=runs or RUNS, every=0.05):
        d = _read(n, runs); was = json.dumps(d); open_[key] = d
        try: yield d
        finally: del open_[key]
        if json.dumps(d) != was: _write(n, d, runs)

def change(n, runs=None, drop=(), **keys):
    """#5692: drop and set these keys in the start record of n, whatever another process wrote meanwhile. -> the new record."""
    with edit(n, runs) as d:
        for k in drop: d.pop(k, None)
        d.update(keys)
        return dict(d)

def issue_of(n):
    """An issue number (int > 0) or None (desks, the observer, the retro: n = 0, not an issue)."""
    try: k = int(n)
    except (TypeError, ValueError): return None
    return k if k > 0 else None

def count(n, runs=None): return int(_read(n, runs).get("count", 0) or 0)

def hit(n, runs=None):
    """True when issue n was parked by the limit and not reset since."""
    return bool(_read(n, runs).get("parked"))

def take(n, what, head="", runs=None, lim=None, now=None, day_lim=None):
    """Count one model start of issue n (what = review|fix|worker|send|...; head = the PR head when known).
    Raises LimitHit (and starts nothing) at the limit; the first time it also calls ON_LIMIT once. lim 0 = off."""
    k = issue_of(n)
    if k is None: return
    dlim = (day_limit() if lim is None else 0) if day_lim is None else day_lim     # #4957: an explicit lim (a test / hand call) leaves the day rule off unless day_lim is given
    lim = limit() if lim is None else lim
    if lim <= 0: return
    if what.startswith(PR_STEPS) and not head: head = _head_of(k, what)       # read before the lock
    with edit(k, runs) as d: why, tell = _pr_step(k, d, what, head, now) if what.startswith(PR_STEPS) else _count_start(k, d, what, runs, lim, dlim, now, head)
    if not why: return
    _refused(k, what, head, runs, tell)
    raise LimitHit(why)

def refuse_day(n, what, head="", runs=None, now=None):
    """#6849: a work start the day limit would refuse, asked before anything starts: the same park and one alarm as take(), nothing counted."""
    k, dlim = issue_of(n), day_limit()
    if k is None or dlim <= 0: return
    with edit(k, runs) as d: why, tell = ("", None) if d.get("parked") else _day_block(k, d, what, runs, dlim, now)
    if why: _refused(k, what, head, runs, tell)

def _refused(k, what, head, runs, tell):
    if not what.startswith(PR_STEPS + FREE): change(k, runs, work_refused=(head or _head_of(k, what))[:12] or "?")    # #5575: the PR head a refused work start was for ('?' = unknown: no merge release either)
    try:
        if tell: tell()               # #5692: after the lock is released: ON_LIMIT and ON_DAY write the record too
    except Exception: pass

def _head_of(n, what):
    try: return (HEAD_OF(n, what) if HEAD_OF else "") or ""
    except Exception: return ""

def _count_start(k, d, what, runs, lim, dlim, now, head):
    """take() inside the lock: count the start in d. -> (why it is refused, the ON_... call to make after the lock is released); ("", None) = counted."""
    c, over = int(d.get("count", 0) or 0), ""
    if what.startswith("plan-") and d.get("stage") == "replanned" and d.get("planner_pending"):   # #4343: the ONE planner run of a capped task that is its own diagnosis (a comment, no diagnosis issue): not counted, the park does not refuse it, and it cannot be used twice
        d.pop("planner_pending", None)
        d["seq"] = int(d.get("seq", 0) or 0) + 1; d.setdefault("log", []).append({"ts": int(time.time() if now is None else now), "what": what, "head": "", "free": True, "planner": True}); d["log"] = d["log"][-50:]
        return "", None
    free = what.startswith(FREE)                                        # #4311: a planner run takes no start; the token ceiling and a park still hold
    if not free and not d.get("parked"):
        why, tell = _day_block(k, d, what, runs, dlim, now)
        if why: return why, tell       # #4957: the 6th real start of the Israel day
    import hold_rules
    def token_over():                                            # #3674: the token ceiling holds like the cap (3x the median task of the last 7 days)
        try: import run_cap; return run_cap.token_block(k, d, runs)
        except Exception: return ""
    base, lim = lim, hold_rules.starts_limit(d, lim)
    if c < lim or free: over = token_over()
    if not free and (c >= lim or over) and hold_rules.extend(k, d, runs, now):     # #5280: made progress: 50% more, once
        lim = hold_rules.starts_limit(d, base); over = token_over() if c < lim else ""
    if (c >= lim and not free) or over or d.get("parked") or d.get("stage") == "parked-final":     # a park flag (#3674: also a stall park below the cap) refuses every path
        first = not d.get("parked")
        if first:
            d["parked"] = time.time() if now is None else now
            d["limit_why"] = over or f"{c} model starts (cap {lim})"      # the real cause for the park comment / diagnosis issue (#3674: a token ceiling hit is no cap hit)
        tell = (lambda: ON_LIMIT(k, c, what)) if (first or d.get("rereview_out")) and ON_LIMIT else None             # #3699 / #5279: out of the hold for a PR step: a refused fix start puts the hold back
        return f"#{k}: {over or f'{c} model starts (limit {lim})'}; {what} not started, the issue is parked", tell
    if not free: d["count"] = c + 1; _day_add(k, 1, runs, now)
    d["seq"] = int(d.get("seq", 0) or 0) + 1; d.setdefault("log", []).append({"ts": int(time.time() if now is None else now), "what": what, "head": (head or "")[:12], **({"free": True} if free else {})})
    d["log"] = d["log"][-50:]
    return "", None

# ---------- #5279: the steps of an open PR and their own brake.
def step_name(what):
    """'review-12-2' -> 'review', 'review-12-sec1' -> 'review-sec', 'approver-99' -> 'approver', 'review-12-pr99' -> 'review'."""
    return re.sub(r"-pr\d+$|-?\d+", "", what)

def step_pr(what):
    """The PR a step name carries ('approver-99', 'review-12-pr99' -> 99), else None: then it is the task's own PR. A task may have several PRs (#5857)."""
    m = re.search(r"^approver-(\d+)$|-pr(\d+)$", what)
    return int(m[1] or m[2]) if m else None

def _pr_step(k, d, what, head, now):
    """Log one start of a PR step in d (never counted). The third start of the same step on the same head is refused with ON_STEP. -> as _count_start."""
    step, key = step_name(what), ""
    if head:
        key = f"{step}@{head[:12]}"
        steps = d.setdefault("steps", {})
        if int(steps.get(key, 0)) >= STEP_MAX:
            first = key not in d.get("step_told", [])
            d["step_told"] = (d.get("step_told", []) + [key])[-20:] if first else d["step_told"]
            d["step_blocked"], d["step_blocked_pr"] = head, step_pr(what)      # #5857: the PR it is about; None = the task's own
            return (f"#{k}: the {step} step already started {STEP_MAX} times on head {head[:7]}; {what} not started (#5279)",
                    (lambda: ON_STEP(k, step, head, first)) if ON_STEP else None)
        steps[key] = int(steps.get(key, 0)) + 1
        d["steps"] = dict(list(steps.items())[-20:])
    d["seq"] = int(d.get("seq", 0) or 0) + 1
    d.setdefault("log", []).append({"ts": int(time.time() if now is None else now), "what": what, "head": head[:12], "free": True})
    d["log"] = d["log"][-50:]
    return "", None

def unstep(n, what, runs=None):
    """A start of a PR step that failed ran nothing: it does not use up the brake."""
    k = issue_of(n)
    if k is None or not what.startswith(PR_STEPS): return
    with edit(k, runs) as d:
        last = (d.get("log") or [{}])[-1]
        key = f"{step_name(what)}@{last.get('head', '')}"
        if last.get("what") == what and d.get("steps", {}).get(key): d["steps"][key] -= 1

# ---------- #4957: the day rule and the wait throttle.
# Day rule: more than day_start_limit (5) real model starts (take() keeps them: worker, fix round, send; not FREE / GATE, not refunded) of one task in one Israel day
# = no start, the task is parked (blocked + manual) and ONE alarm line goes out. Kept in its own file (end_run / reset() never touch it; a hand `reset` does).
DAY_LIMIT = 5
ON_DAY = None       # runner.py sets it: on_day(n, limit) labels the task blocked + manual and sends the one alarm line (no model, no planner)

def day_limit():
    """Real model starts per task per Israel day (config day_start_limit, 5; 0 = off)."""
    try: cfg = localcfg.load(HERE)
    except (OSError, ValueError): cfg = {}
    try: return int(cfg.get("day_start_limit", DAY_LIMIT))
    except (TypeError, ValueError): return DAY_LIMIT

def _day_file(n, runs=None): return Path(runs or RUNS) / str(n) / "day_starts.json"

def _day_read(n, runs=None, now=None):
    import israel_time
    try: d = json.loads(_day_file(n, runs).read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    today = israel_time.day(now)
    return d if isinstance(d, dict) and d.get("day") == today else {"day": today, "count": 0}

def seq(n, runs=None):
    """#4957: how many model starts of issue n take() has logged (free and gate starts too, never reset): a run that moves it called a model."""
    return int(_read(n, runs).get("seq", 0) or 0)

def day_count(n, runs=None, now=None):
    """Real model starts of issue n today (Israel day)."""
    return int(_day_read(n, runs, now).get("count", 0) or 0)

def _day_write(n, d, runs=None):
    f = _day_file(n, runs); f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(d), encoding="utf-8")

def _day_add(n, k, runs=None, now=None):
    d = _day_read(n, runs, now); d["count"] = max(0, int(d.get("count", 0) or 0) + k); _day_write(n, d, runs)

def clear_day(n, runs=None):
    """A hand reset, or the canary's new run: today's count and the wait throttle start again."""
    _day_file(n, runs).unlink(missing_ok=True); _throttle_file(n, runs).unlink(missing_ok=True)

def _day_block(n, s, what, runs, dlim, now):
    """The (dlim+1)th real start of the day: park (once a day: ON_DAY) and refuse; s = the start record. -> as _count_start; ("", None) under the limit."""
    d = _day_read(n, runs, now)
    if dlim <= 0 or int(d.get("count", 0) or 0) < dlim: return "", None
    first = not d.get("alarmed")
    if first: d["alarmed"] = True; _day_write(n, d, runs)
    again = bool(s.pop("rereview_out", None))           # #5279: a refused worker / fix start puts the hold back
    s["day_hold"] = True                                # ... day_hold = auto_resume may leave this hold for a PR step
    return (f"#{n}: more than {dlim} model starts today; {what} not started, the issue is parked (#4957)",
            (lambda: ON_DAY(n, dlim)) if (first or again) and ON_DAY else None)

# Wait throttle: a run that ended WAITING or RETRY with no model call is not entered again for THROTTLE_S unless the PR head or the gate state changed
# (the fingerprint). A pass that re-entered such a task every ~5 min (3893, 3978, 4345 on 17-18 Dec; 4172, 4233 on 20 Dec) did nothing but refund and wait.
THROTTLE_S = 30 * 60

def _throttle_file(n, runs=None): return Path(runs or RUNS) / str(n) / "next_try.json"

def _throttle_read(n, runs=None):
    try: t = json.loads(_throttle_file(n, runs).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return t if isinstance(t, dict) else {}

def _throttle_write(n, t, runs=None):
    f = _throttle_file(n, runs); f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(t), encoding="utf-8")

# Hourly limit (#5329): the fingerprint moves with every main merge, finished check and comment, so a waiting task was still entered 4 times in an hour (5254, 22 Dec).
# After WAIT_RUNS no-model waits in WAIT_WINDOW_S the task is entered again only when its "gate" part changed (runner.wait_fp: verdict, red checks, owner / approver gate).
WAIT_RUNS, WAIT_WINDOW_S = 2, 60 * 60

def _gate_part(fp):
    """The part of a fingerprint that beats the hourly limit ('' = none in it: never limited)."""
    try: d = json.loads(fp or "{}")
    except ValueError: return ""
    return json.dumps(d["gate"]) if isinstance(d, dict) and d.get("gate") else ""

def _recent(t, now): return [x for x in t.get("runs") or [] if 0 <= now - x < WAIT_WINDOW_S]

def throttled(n, fp, runs=None, now=None):
    """True while issue n must not be entered: its last no-model wait is under THROTTLE_S old and its fingerprint is unchanged, or it had WAIT_RUNS such waits
    in WAIT_WINDOW_S and the gate part of its fingerprint is unchanged (#5329). An empty fingerprint never throttles."""
    if not fp: return False
    now = time.time() if now is None else now
    t = _throttle_read(n, runs)
    if t.get("fp") == fp and float(t.get("until") or 0) > now: return True
    gate = _gate_part(fp)
    return bool(gate) and _gate_part(t.get("fp")) == gate and len(_recent(t, now)) >= WAIT_RUNS

def note_wait(n, fp, runs=None, now=None):
    """The run of issue n ended WAITING / RETRY with no model call: one more wait of the hour; not entered again for THROTTLE_S while `fp` stays the same."""
    now = time.time() if now is None else now
    _throttle_write(n, {"fp": fp, "until": now + THROTTLE_S if fp else 0, "runs": _recent(_throttle_read(n, runs), now) + [now]}, runs)

def note_ran(n, runs=None):
    """The run did work: the next pass may enter at once. The waits before it still count for the hour (#5329)."""
    if t := _throttle_read(n, runs): _throttle_write(n, {"fp": "", "until": 0, "runs": t.get("runs") or []}, runs)

# ---------- #5575: a hold that no script takes off.
def confirmed(n, runs=None):
    """The orchestrator confirmed the park of issue n: no script releases it (a hand reset ends it)."""
    return issue_of(n) is not None and bool(_read(n, runs).get("confirmed"))

def releases_confirmed(n, add=(), remove=()):
    """True (and one line) when this label write would take the hold off a confirmed park: runner.set_labels then writes nothing."""
    import no_lane as NL
    if not NL.held(remove) or NL.held(add) or not confirmed(n): return False      # #6594: a relabel from one held label to another is no release
    print(f"#{n}: its park is confirmed (starts.py confirm): labels not released"); return True

def unless_limit(s, line):
    """A refused cloud start s: the start limit parked the task (a park, never STUCK) -> LimitHit; any other refusal -> line."""
    if s.get("limit"): raise LimitHit(s.get("error", "?"))
    return line

def _gh_edit(*args):
    """The one gh write of this module, through runner.gh (#1861, test_no_gh_bypass)."""
    rc, out = __import__("runner").gh(*args)
    if rc: raise SystemExit(f"confirmed, but the labels were not written: {out.strip()[:200]}")

def confirm(n, runs=None, edit=_gh_edit):
    """The orchestrator's `keep it parked`: remember it and put blocked + hand on the issue, so every script that skips a held task leaves it."""
    change(n, runs, confirmed=int(time.time()))
    edit("issue", "edit", str(n), "--add-label", "blocked", "--add-label", "hand", "--remove-label", "ready-for-agent")

def stays_parked(n, step, sha="", runs=None):
    """True = auto_resume must not take the hold of n off for `step`: the park is confirmed, or a work start (a fix round) was refused and the
    limit still refuses it, so the step would only lead to the same park. A merge of a newer head than the refused one needs no work start."""
    d = _read(n, runs)
    if d.get("confirmed"): return True
    head = d.get("work_refused")
    if not head: return False
    lim = day_limit()
    if not (d.get("parked") or d.get("stage") == "parked-final" or (d.get("day_hold") and lim > 0 and day_count(n, runs) >= lim)): return False
    return not (step == "merge" and head != "?" and sha and not sha.startswith(head[:7]))

def refund(n, base, runs=None, why="waiting"):
    """#1662: a run that only WAITED (an open PR waits for the owner's merge OK, a review, a tester or a running fix round) did no
    work: the starts it took go back, the count is `base` (the count when the run began) again. Never above the current count,
    never for a parked issue (a look by hand resets it), never below 0. -> how many starts were given back."""
    k = issue_of(n)
    if k is None: return 0
    with edit(k, runs) as d:
        c = int(d.get("count", 0) or 0)
        b = max(0, min(int(base or 0), c))
        if d.get("parked") or b >= c: return 0
        d["count"] = b
        _day_add(k, -(c - b), runs)                 # #4957: a refunded start is no real start of the day
        d.setdefault("log", []).append({"ts": int(time.time()), "what": f"refund:{why}", "head": "", "back": c - b})
        d["log"] = d["log"][-50:]
    return c - b

APPROVER_MAX = 3

def approver_lock(n, runs=None):
    """Serialize approver launches, cap notices and hand resets for the task."""
    return FileLock(f"approver-cap-{n}", wait=True, runs=runs or RUNS, every=0.1)

def approver_budget(n, pr, repo, runs=None):
    return _read(n, runs).get("approver_budgets", {}).get(f"{repo}#{pr}", {})

def save_approver_budget(n, pr, repo, budget, runs=None):
    with edit(n, runs) as d:
        d.setdefault("approver_budgets", {})[f"{repo}#{pr}"] = budget

def end_run(n, runs=None):
    """#1425: a run is DONE: the count of the next run starts at 0 (a rolling issue such as the canary #653 must not add up its
    runs). A parked issue keeps its count (only a look by hand resets it). A real loop inside one run still hits the limit."""
    k = issue_of(n)
    if k is None: return
    with edit(k, runs) as d:
        if not d.get("parked"): reset(k, runs, keep_approver=True)

def reset(n, runs=None, *, keep_approver=False):
    """After a look by hand: the count starts at 0 again (the labels blocked/manual are removed by hand).
    #3831: the token ceiling counts only runs after this moment (tok_since = now), so a rolling issue's old runs do not add up."""
    lock = contextlib.nullcontext() if keep_approver else approver_lock(n, runs)
    with lock, edit(n, runs) as d:
        new = {"tok_since": int(time.time())}
        if keep_approver and "approver_budgets" in d:
            new["approver_budgets"] = d["approver_budgets"]
        if d.get("seq"): new["seq"] = d["seq"]            # #4957: the model-start sequence never goes back
        if d.get("diag_done"): new["diag_done"] = True    # #4311: a task never gets a second diagnosis, a hand reset does not give it back
        d.clear(); d.update(new)

if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "reset":
        reset(int(sys.argv[2])); clear_day(int(sys.argv[2])); print(f"#{sys.argv[2]}: model start count, today's count and the wait throttle reset")   # #4957: a look by hand also gives the day count back
    elif len(sys.argv) == 3 and sys.argv[1] == "confirm":
        confirm(int(sys.argv[2])); print(f"#{sys.argv[2]}: the park is confirmed; no script releases it until `starts.py reset {sys.argv[2]}`")   # #5575
    elif len(sys.argv) == 3 and sys.argv[1] == "show":
        print(json.dumps(_read(int(sys.argv[2])), indent=1))
    else:
        print("usage: starts.py reset|confirm|show <issue>"); sys.exit(2)
