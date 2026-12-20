"""#1259: hard limit on model starts per issue, across every restart path, kept on disk (survives a runner restart).

Every model start for an issue (cloud launch, a message sent to its cloud session, a local claude window) calls take().
The count lives in .runs/<n>/model_starts.json; a new run, a watchdog restart, an auto-resume or a hand --cloud-review
all add to the same count (a per-head count alone is not enough: the head moves every fix round).
#4957: a day rule on top (take_day): more than day_start_limit (5) entries of one task into the run function in one Israel day = no start, blocked + manual, one alarm line.
At the limit: no start, the issue is parked (blocked + manual, so no restart path takes it again) and ONE alarm goes out.
Config: model_start_limit in config.toml (0 = off). After a look by hand: `python3 tools/runner/starts.py reset <n>`.
"""
import json, os, sys, time
from pathlib import Path
import localcfg   # #1837: config.toml + the owner's config.local.toml

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")      # same as runner.py / remote.py
DEFAULT_LIMIT = 6      # #3674: cap 6 agent runs per task (was 10)
FREE = ("resolve-", "review", "plan-")   # #4311: only worker and fix runs count toward the cap; a merge-main resolve, a review and a planner run are logged, never counted (a park and the token ceiling still hold)
GATE = ("approver-", "test-")      # #4032: the merge gate of a reviewed PR (approver, tester) is not the task's work: logged, never counted against the cap

def limit():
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

def governor(runs=None):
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
    f.write_text(json.dumps(d), encoding="utf-8")

def issue_of(n):
    """An issue number (int > 0) or None (desks, the observer, the retro: n = 0, not an issue)."""
    try: k = int(n)
    except (TypeError, ValueError): return None
    return k if k > 0 else None

def count(n, runs=None): return int(_read(n, runs).get("count", 0) or 0)

def hit(n, runs=None):
    """True when issue n was parked by the limit and not reset since."""
    return bool(_read(n, runs).get("parked"))

def take(n, what, head="", runs=None, lim=None, now=None):
    """Count one model start of issue n (what = review|fix|worker|send|...; head = the PR head when known).
    Raises LimitHit (and starts nothing) at the limit; the first time it also calls ON_LIMIT once. lim 0 = off."""
    k = issue_of(n)
    if k is None: return
    lim = limit() if lim is None else lim
    if lim <= 0: return
    d = _read(k, runs)
    c = int(d.get("count", 0) or 0)
    over = ""
    if what.startswith("review") and has_grant(k, runs) and c >= lim:       # #3699: the one free re-review of a new head (a PR that had a PASS), granted by grant_rereview; the token ceiling still holds
        try: import run_cap; over = run_cap.token_block(k, d, runs)
        except Exception: over = ""
        if not over and d.get("stage") != "parked-final":
            d["count"] = c + 1; d["rereview_grant"] = ""
            d.setdefault("log", []).append({"ts": int(time.time() if now is None else now), "what": "rereview-free", "head": (head or "")[:12]})
            d["log"] = d["log"][-50:]
            _write(k, d, runs); return
    if what.startswith("plan-") and d.get("stage") == "replanned" and d.get("planner_pending"):   # #4343: the ONE planner run of a capped task that is its own diagnosis (a comment, no diagnosis issue): not counted, the park does not refuse it, and it cannot be used twice
        d.pop("planner_pending", None)
        d.setdefault("log", []).append({"ts": int(time.time() if now is None else now), "what": what, "head": "", "free": True, "planner": True}); d["log"] = d["log"][-50:]
        _write(k, d, runs); return
    free = what.startswith(GATE + FREE)                                 # #4032: a gate start takes no start; #4311: a FREE start (resolve / review / plan) neither; the token ceiling and a park still hold
    if c < lim or free:                                          # #3674: the token ceiling holds like the cap (3x the median task of the last 7 days)
        try: import run_cap; over = run_cap.token_block(k, d, runs)
        except Exception: over = ""
    if (c >= lim and not free) or over or d.get("parked") or d.get("stage") == "parked-final":     # a park flag (#3674: also a stall park below the cap) refuses every path
        first = not d.get("parked")
        void = bool(d.get("rereview_grant")) and not what.startswith("review")   # #3699: a non-review start refused here voids the grant, so refused() holds the parked task again
        if first:
            d["parked"] = time.time() if now is None else now
            d["limit_why"] = over or f"{c} model starts (cap {lim})"      # the real cause for the park comment / diagnosis issue (#3674: a token ceiling hit is no cap hit)
        if void: d["rereview_grant"] = ""
        if first or void: _write(k, d, runs)
        if (first or d.get("rereview_out")) and ON_LIMIT:             # #3699: out of the cap hold for its free re-review: a refused start puts the hold back
            try: ON_LIMIT(k, c, what)
            except Exception: pass
        raise LimitHit(f"#{k}: {over or f'{c} model starts (limit {lim})'}; {what} not started, the issue is parked")
    if not free: d["count"] = c + 1
    if what.startswith("review"): d["rereview_grant"] = ""       # #3699: every review start uses the grant (the normal under-cap path too), never a leftover
    d.setdefault("log", []).append({"ts": int(time.time() if now is None else now), "what": what, "head": (head or "")[:12], **({"free": True} if free else {})})
    d["log"] = d["log"][-50:]
    _write(k, d, runs)

# ---------- #4957: the day rule. The cap above counts model starts and a waiting resume run is refunded (#1662), so a task whose open PR kept
# waiting (owner gate, merge-OK, approver) was re-entered every 5 min (171 lane runs of 3 tasks on 17-18 Dec) and never reached the cap. The day rule counts
# every entry of a task into the runner's run function (worker, fix, resume), per Israel day, in its own file (end_run / reset / refund never touch it).
DAY_LIMIT = 5
ON_DAY = None       # runner.py sets it: on_day(n, count) labels the task blocked + manual and sends the one alarm line (no model, no planner)

def day_limit():
    """Entries per task per Israel day (config day_start_limit, 5; 0 = off)."""
    try: cfg = localcfg.load(HERE)
    except (OSError, ValueError): cfg = {}
    try: return int(cfg.get("day_start_limit", DAY_LIMIT))
    except (TypeError, ValueError): return DAY_LIMIT

def _day_file(n, runs=None): return Path(runs or RUNS) / str(n) / "day_starts.json"

def take_day(n, labels=(), runs=None, lim=None, now=None):
    """Count one entry of issue n into the run function today (Israel day). The (lim+1)th is refused with LimitHit and starts nothing; the first refusal
    of the day calls ON_DAY once (park + one alarm line). The canary (rolling, own slot) is exempt. A hand `reset <n>` clears the count; the next day starts at 0."""
    k = issue_of(n)
    lim = day_limit() if lim is None else lim
    if k is None or lim <= 0 or "canary" in (labels or ()): return
    import israel_time
    today = israel_time.day(now)
    f = _day_file(k, runs)
    try: d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    if not isinstance(d, dict) or d.get("day") != today: d = {"day": today, "count": 0}
    if int(d.get("count", 0) or 0) >= lim:
        first = not d.get("alarmed")
        d["alarmed"] = True; d["count"] = int(d["count"]) + 1
        f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(d), encoding="utf-8")
        if first and ON_DAY:
            try: ON_DAY(k, lim)
            except Exception: pass
        raise LimitHit(f"#{k}: more than {lim} run starts today; not started, the issue is parked (#4957)")
    d["count"] = int(d.get("count", 0) or 0) + 1
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(d), encoding="utf-8")

def has_grant(n, runs=None, head=None):
    """#3699: a free re-review is granted and not yet used; with `head`, only when it was granted for exactly that head."""
    g = _read(n, runs).get("rereview_grant")
    return bool(g) and (head is None or g == head)

def grant_rereview(n, head, had_pass, runs=None):
    """#3699: a PR that already had a review PASS on an earlier head and now needs a re-check (main was merged in) may take ONE review start past the run cap,
    once per head (bounded; the token ceiling still holds in take()). -> 'granted' | 'have' (already granted, unused) | 'used' (this head had its free one) | 'none' (no earlier PASS / parked for good / token ceiling)."""
    k = issue_of(n)
    if k is None or not had_pass or not head: return "none"
    d = _read(k, runs)
    if d.get("stage") == "parked-final": return "none"
    try: import run_cap; over = run_cap.token_block(k, d, runs)
    except Exception: over = ""
    if over: return "none"
    if d.get("rereview_grant") == head: return "have"
    if head in d.get("rereview_heads", []): return "used"
    d["rereview_grant"] = head
    d["rereview_heads"] = (d.get("rereview_heads", []) + [head])[-20:]
    _write(k, d, runs)
    return "granted"

def refund(n, base, runs=None, why="waiting"):
    """#1662: a run that only WAITED (an open PR waits for the owner's merge OK, a review, a tester or a running fix round) did no
    work: the starts it took go back, the count is `base` (the count when the run began) again. Never above the current count,
    never for a parked issue (a look by hand resets it), never below 0. -> how many starts were given back."""
    k = issue_of(n)
    if k is None or hit(k, runs): return 0
    d = _read(k, runs)
    c = int(d.get("count", 0) or 0)
    b = max(0, min(int(base or 0), c))
    if b >= c: return 0
    d["count"] = b
    d.setdefault("log", []).append({"ts": int(time.time()), "what": f"refund:{why}", "head": "", "back": c - b})
    d["log"] = d["log"][-50:]
    _write(k, d, runs)
    return c - b

def end_run(n, runs=None):
    """#1425: a run is DONE: the count of the next run starts at 0 (a rolling issue such as the canary #653 must not add up its
    runs). A parked issue keeps its count (only a look by hand resets it). A real loop inside one run still hits the limit."""
    k = issue_of(n)
    if k is not None and not hit(k, runs): reset(k, runs)

def reset(n, runs=None):
    """After a look by hand: the count starts at 0 again (the labels blocked/manual are removed by hand).
    #3831: the token ceiling counts only runs after this moment (tok_since = now), so a rolling issue's old runs do not add up."""
    old = _read(n, runs)
    new = {"tok_since": int(time.time())}
    if old.get("diag_done"): new["diag_done"] = True      # #4311: a task never gets a second diagnosis, a hand reset does not give it back
    _write(n, new, runs)

if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "reset":
        reset(int(sys.argv[2])); _day_file(int(sys.argv[2])).unlink(missing_ok=True); print(f"#{sys.argv[2]}: model start count and today's run count reset")   # #4957: a look by hand also gives the day count back
    elif len(sys.argv) == 3 and sys.argv[1] == "show":
        print(json.dumps(_read(int(sys.argv[2])), indent=1))
    else:
        print("usage: starts.py reset|show <issue>"); sys.exit(2)
