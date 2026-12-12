"""#3674 review severity part 1: every agent run of a task counts (starts.take, cap 6) and has a token ceiling; this module holds the rest.

- refused(n, labels): the dispatcher's check (a blocked task, a parked-for-good task, a task at the cap or over its token ceiling never starts).
- ceiling / task_tokens / token_block: per-task token ceiling = token_ceiling_mult (3) x the median tokens of a task merged in the last 7 days
  (tokens = input + output of the run lines in stats.jsonl, #2051; cache reads are not counted; too little data = no ceiling).
- tighten(gv, ...): the governor lowers the cap and the ceiling while over pace (pace_far / budget zero); starts.limit() reads it from governor.json.
- on_cap(n, why, ...): the at-cap flow. First time: blocked label + park flag, ONE diagnosis issue, ONE planner run (re-spec or split); when the
  planner frees the task the watchdog calls release() and the counter starts at 0. A second failure after that: parked for good (blocked + parked-final), no alarm,
  no new issue; it only shows in the daily summary line (summary_line: rounds per task + downgrade rate).
- watchdog_tick: parks a task over the cap or with no state change in stall_park_hours (6 h); repairs a park flag whose blocked label was never added (#3388).
State per task: .runs/<n>/model_starts.json (starts.py) with the keys stage ('' | replanned | parked-final), stage_at, rounds (runs of earlier rounds), tok_since, diag.
Run: python3 tools/runner/test_run_cap.py"""
import json, os, time
from pathlib import Path
import starts, localcfg

HERE = Path(__file__).resolve().parent
RUNS = starts.RUNS
DAY = 86400
NOW = time.time            # tests swap it
SKIP = {"manual", "later", "ready-for-human", "needs-triage", "owner-merge", "no-automerge"}   # a task waiting for a person is not stalled
_cache = {}

def cfg():
    try: return localcfg.load(HERE)
    except (OSError, ValueError): return {}

def _num(key, default):
    try: return float(cfg().get(key, default))
    except (TypeError, ValueError): return float(default)

# ---------- tokens
def load_events(runs=None, tail=30000):
    f = Path(runs or RUNS) / "stats.jsonl"
    try: st = f.stat()
    except OSError: return []
    key = (str(f), st.st_mtime_ns, st.st_size)
    if _cache.get("k") == key: return _cache["v"]
    out = []
    try:
        for l in f.read_text(encoding="utf-8").splitlines()[-tail:]:
            try: out.append(json.loads(l))
            except ValueError: pass
    except OSError: pass
    _cache.update(k=key, v=out)
    return out

def task_tokens(events, n, since=0):
    """pure: input + output tokens of the run lines of task n since `since` (cache reads are not counted)."""
    t = 0
    for e in events:
        if isinstance(e, dict) and e.get("issue") == n and e.get("role") and e.get("ts", 0) >= since:
            t += int(e.get("input") or 0) + int(e.get("output") or 0)
    return t

def median(xs):
    xs = sorted(xs); k = len(xs)
    return 0 if not k else (xs[k // 2] if k % 2 else (xs[k // 2 - 1] + xs[k // 2]) / 2)

def ceiling(events, now, mult, min_tasks=3):
    """pure: mult x the median tokens of a task merged in the last 7 days. 0 = no ceiling (mult 0, or fewer than min_tasks merged tasks with numbers)."""
    if not mult or mult <= 0: return 0
    merged = {e["issue"] for e in events if isinstance(e, dict) and e.get("event") == "merged" and e.get("issue") is not None and e.get("ts", 0) >= now - 7 * DAY}
    per = [t for t in (task_tokens(events, n) for n in merged) if t > 0]
    return int(median(per) * mult) if len(per) >= min_tasks else 0

def mult_now(runs=None):
    m = _num("token_ceiling_mult", 3)
    t = float(starts.governor(runs).get("token_mult") or 0)
    return min(m, t) if t > 0 else m

def token_block(n, d=None, runs=None):
    """'' or the reason: task n used its token ceiling (since its last re-spec)."""
    d = starts._read(n, runs) if d is None else d
    ev = load_events(runs)
    if not ev: return ""
    limit = ceiling(ev, NOW(), mult_now(runs))
    if not limit: return ""
    used = task_tokens(ev, n, int(d.get("tok_since") or 0))
    return f"token ceiling reached ({used} of {limit})" if used >= limit else ""

# ---------- the dispatcher check
def cap_hold(n, runs=None, d=None):
    """#3699: n is in the run cap's own hold (on_cap: blocked + manual, stage replanned, the planner has not freed it yet), not in a hand `manual` hold."""
    d = starts._read(n, runs) if d is None else d
    return d.get("stage") == "replanned" and not d.get("released")

def out_for_rereview(n, head, runs=None):
    """#3699: auto_resume took the cap hold's labels off for its one free re-review of `head`: the watchdog must not read that as the planner's release."""
    d = starts._read(n, runs); d["rereview_out"] = head; starts._write(n, d, runs)

def refused(n, labels, runs=None, lim=None):
    """'' (may start) or why the dispatcher must not start an agent run for task n."""
    if "blocked" in (labels or ()): return "blocked"
    d = starts._read(n, runs)
    if d.get("stage") == "parked-final": return "parked for good (second failure at the cap)"
    if d.get("rereview_grant") and "manual" not in (labels or ()) and cap_hold(n, runs, d) and not token_block(n, d, runs): return ""   # #3699: the one free re-review skips the cap of the cap hold only, never a hand hold; take() voids the grant when it refuses a non-review start
    lim = starts.limit() if lim is None else lim
    if lim > 0 and int(d.get("count", 0) or 0) >= lim: return f"at the cap ({d.get('count')} runs, cap {lim})"
    if d.get("parked"): return "parked at the cap"
    return token_block(n, d, runs)

# ---------- the governor
def tighten(gv, base_cap, base_mult, minimum):
    """pure: the governor decision with run_cap and token_mult; over pace (pace_far / budget zero) lowers both."""
    over = bool(gv.get("pace_far") or gv.get("budget_zero"))
    cap = max(int(minimum), int(base_cap) - 2) if over else int(base_cap)
    return {**gv, "run_cap": min(cap, int(base_cap)), "token_mult": round(base_mult * (0.75 if over else 1.0), 3)}

def governor_step(gv):
    """The runner's governor pass: the cap and the ceiling of this decision. Never raises."""
    try:
        if int(cfg().get("model_start_limit", starts.DEFAULT_LIMIT)) <= 0: return gv
        return tighten(gv, int(cfg().get("model_start_limit", starts.DEFAULT_LIMIT)), _num("token_ceiling_mult", 3), int(_num("run_cap_min", 3)))
    except Exception: return gv

# ---------- the at-cap flow
def _prompt(n, diag, why):
    return (f"Planner run (#3674) for issue #{n}: its agent runs hit the cap ({why}) and it is labelled blocked. Diagnosis issue: #{diag}. "
            f"Read issue #{n} and its PR/comments, find why the runs did not finish, then do ONE of: (a) rewrite its Acceptance list smaller and clearer, or "
            f"(b) split it into smaller issues (`python3 tools/file.py issue ...`, `Blocked by` where they overlap) and close #{n} with a comment. "
            f"If you re-spec, remove the labels blocked and manual from #{n} and add ready-for-agent. Do not change code. "
            f"Post `RESULT: DONE <what you did>` on #{diag}. No play data, never the kid's name.")

def on_cap(n, why, *, set_labels, file_issue, start_planner, comment, runs=None, now=None):
    """The task hit the cap / the token ceiling / stalled. -> 'replanned' (first time), 'parked-final' (second failure) or 'rehold' (#3699: back into
    the hold after the free re-review). Idempotent per stage.
    The park flag (starts.hit) is set at once and stays until the planner frees the task (release(): the watchdog sees the labels gone):
    every restart path is refused meanwhile, not only the dispatcher."""
    now = NOW() if now is None else now
    d = starts._read(n, runs)
    stage, count = d.get("stage", ""), int(d.get("count", 0) or 0)
    if stage == "parked-final": return "parked-final"
    if stage == "replanned" and not d.get("released"):                                      # the cap hold (#3699: this stage without `released` tells it from a hand manual)
        if not d.get("rereview_out"): return "replanned"                                    # the same event seen again: the planner has not freed the task yet
        set_labels(n, add=["blocked"], remove=["in-progress", "ready-for-agent"])           # #3699: a start refused after its free re-review: back into the hold
        d.pop("rereview_out", None); d.pop("seen_blocked", None); starts._write(n, d, runs) # the watchdog sees the label again before any release (#3388)
        comment(n, f"Runner (#3699): {why}; back in the cap hold (blocked) after its one free re-review.")
        return "rehold"
    if stage == "replanned":                                                                # a second failure after the re-spec: parked for good, no alarm, no issue
        set_labels(n, add=["blocked", "parked-final"], remove=["in-progress", "ready-for-agent"])
        d.update(stage="parked-final", stage_at=int(now), parked=d.get("parked") or int(now), rounds=int(d.get("rounds", 0) or 0) + count, why=why[:200])
        starts._write(n, d, runs)
        comment(n, f"Runner (#3674): second failure after the re-spec ({why}); parked for good (blocked + parked-final). It shows only in the daily summary.")
        return "parked-final"
    set_labels(n, add=["blocked"], remove=["in-progress", "ready-for-agent"])
    diag = None
    try: diag = file_issue(f"Diagnosis: #{n} hit the agent-run cap", f"Task #{n} hit its cap ({why}); {count} agent runs so far. "
                           f"Find why the runs did not finish (missing Acceptance, too big, flaky test, conflict loop) and propose a smaller spec or a split. "
                           f"One planner run was started on this issue; a second failure of #{n} parks it for good. (#3674)")
    except Exception: diag = None
    started = False
    if diag:
        try: started = bool(start_planner(diag, n, _prompt(n, diag, why)))
        except Exception: started = False
    d.update(stage="replanned", stage_at=int(now), parked=d.get("parked") or int(now), diag=diag, planner=started, why=why[:200])
    starts._write(n, d, runs)
    comment(n, f"Runner (#3674): {why}. Blocked; diagnosis issue {('#%s' % diag) if diag else 'could not be filed'}; "
               f"{'one planner run re-specs or splits it' if started else 'the planner did not start'}. A second failure parks it for good.")
    return "replanned"

def release(n, runs=None, now=None):
    """The planner freed the re-specced task (blocked/manual labels gone): its counter and token base start again; the next cap hit is the second failure."""
    now = NOW() if now is None else now
    d = starts._read(n, runs)
    d.update(rounds=int(d.get("rounds", 0) or 0) + int(d.get("count", 0) or 0), count=0, released=int(now), tok_since=int(now), stage_at=int(now))
    d.pop("parked", None)
    starts._write(n, d, runs)

# ---------- the watchdog
def release_token(n, d, runs=None, lim=None):
    """#3753: task n was held only because of the token ceiling and is under the (changed) ceiling now: clear the hold flags in its state
    (the token base and the run counter stay: the ceiling still counts from the last re-spec). True = freed; the caller fixes the labels."""
    lim = starts.base_limit() if lim is None else lim
    if int(d.get("count", 0) or 0) >= lim > 0 or token_block(n, d, runs) or not load_events(runs): return False
    for k in ("stage", "parked", "why", "limit_why", "seen_blocked", "rereview_out", "released"): d.pop(k, None)
    starts._write(n, d, runs)
    return True

def watchdog_tick(issues, now, *, set_labels, file_issue, start_planner, comment, runs=None, stall_h=None, lim=None):
    """issues: open issues [{number, labels, updatedAt}]. Parks (on_cap) a task over the cap and an in-progress task with no state change for stall_h hours;
    repairs a park whose blocked label never landed (#3388: a failed label add must not look like 'the planner freed it'); releases a re-specced
    task once its blocked label was seen and is gone. The cap used is the CONFIGURED one: a governor-tightened cap holds new runs only, it never
    parks the running tasks in one tick. -> the issue numbers parked or repaired."""
    stall_h = _num("stall_park_hours", 6) if stall_h is None else stall_h
    lim = starts.base_limit() if lim is None else lim
    done = []
    for i in issues:
        n, labels = i["number"], set(i.get("labels") or [])
        d = starts._read(n, runs)
        stage = d.get("stage", "")
        held = bool(labels & {"blocked", "manual"})
        if stage in ("replanned", "parked-final") and str(d.get("why", "")).startswith("token ceiling") and held and release_token(n, d, runs, lim):   # #3753
            set_labels(n, add=["ready-for-agent"], remove=["blocked", "manual", "parked-final", "in-progress"])
            comment(n, "Runner (#3753): it was held only by the token ceiling and is now under the new one; released.")
            done.append(n); continue
        if stage == "replanned" and not d.get("released"):
            if held:
                if not d.get("seen_blocked"): d["seen_blocked"] = int(now); starts._write(n, d, runs)
            elif d.get("rereview_out"): pass                                               # #3699: out of the hold for its one free re-review, not freed by the planner
            elif d.get("seen_blocked"): release(n, runs, now)                              # the planner freed it
            else: set_labels(n, add=["blocked"], remove=["in-progress", "ready-for-agent"]); done.append(n)   # the label add never landed: add it again
            continue
        if stage == "parked-final":
            if "blocked" not in labels: set_labels(n, add=["blocked", "parked-final"], remove=["in-progress", "ready-for-agent"]); done.append(n)
            continue
        if "blocked" in labels or labels & SKIP: continue
        why = ""
        if d.get("parked"): why = d.get("limit_why") or "the park flag was set but the blocked label was missing"
        elif lim > 0 and int(d.get("count", 0) or 0) >= lim: why = f"{d.get('count')} model starts (cap {lim})"
        elif "in-progress" in labels:
            last = max(_iso(i.get("updatedAt")), int(d.get("stage_at") or 0), max([int(x.get("ts", 0)) for x in d.get("log", [])] or [0]))
            if last and now - last >= stall_h * 3600: why = f"no state change for {int((now - last) // 3600)} h"
        if not why: continue
        on_cap(n, why, set_labels=set_labels, file_issue=file_issue, start_planner=start_planner, comment=comment, runs=runs, now=now)
        done.append(n)
    return done

def _iso(s):
    try: return int(time.mktime(time.strptime(s, "%Y-%m-%dT%H:%M:%SZ")) - time.timezone)
    except (TypeError, ValueError): return 0

# ---------- the daily summary (the only place a parked-for-good task shows)
def summary_line(runs=None, now=None, reviews=None, window_h=24):
    """ONE line: tasks that hit the cap in the window with their rounds (agent runs), parked-for-good ones marked, and the downgrade rate
    (share of reviews that ended with notes only). No alarm."""
    now = NOW() if now is None else now
    rows = []
    for f in sorted(Path(runs or RUNS).glob("*/model_starts.json")):
        try: n = int(f.parent.name); d = json.loads(f.read_text(encoding="utf-8"))
        except (ValueError, OSError): continue
        if not isinstance(d, dict) or not d.get("stage") or now - int(d.get("stage_at") or 0) > window_h * 3600: continue
        rows.append(f"#{n} {int(d.get('rounds', 0) or 0) + int(d.get('count', 0) or 0)} rounds" + (" parked for good" if d["stage"] == "parked-final" else ""))
    if reviews is None:
        reviews = []
        try:
            for l in (Path(runs or RUNS) / "review_log.jsonl").read_text(encoding="utf-8").splitlines()[-2000:]:
                try: r = json.loads(l)
                except ValueError: continue
                if r.get("ts", 0) >= now - window_h * 3600 and r.get("kind") in ("review", "rereview"): reviews.append(r)
        except OSError: pass
    notes = sum(1 for r in reviews if r.get("verdict") == "notes")
    rate = f"{round(100 * notes / len(reviews))}% ({notes} of {len(reviews)} reviews)" if reviews else "unknown (no reviews)"
    return f"RUN-CAP: {'; '.join(rows) if rows else 'no task at the cap'} | downgrade rate {rate}"
