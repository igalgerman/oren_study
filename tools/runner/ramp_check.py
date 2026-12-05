"""#2250 usage-week reset ramp check. The new usage week starts at the governor's week_reset; 10 min later (until 30 min after) a ramp that did not happen is a failure:
ready issues >= 5 and fewer than half of the allowed lanes busy -> ONE alarm per reset to the orchestrator and the inspector (never the owner) that names the cause
(stale AI governor decision | guard refusal | lanes not started), and the stale AI governor decision is refreshed. Changes no config and no lane.
Pure tick(): live = (ready, busy, lanes) or None; dec_at = finish time of the last AI governor step; st = state dict -> new state."""
import json, os, time
from pathlib import Path
import localcfg   # #1837

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
try: _C = localcfg.load(HERE)
except Exception: _C = {}
AFTER_S = float(_C.get("ramp_check_after_min", 10)) * 60
UNTIL_S = float(_C.get("ramp_check_until_min", 30)) * 60
MIN_READY = int(_C.get("ramp_check_min_ready", 5))
STATE = "ramp_check.json"

def cause(gv, dec_at, reset):
    """-> the cause name: the decision is older than the reset | the guard stops the lanes | otherwise the lanes are simply not started."""
    if not isinstance(dec_at, (int, float)) or dec_at < reset: return "stale AI governor decision"
    if gv.get("stop"): return "guard refusal"
    return "lanes not started"

def tick(now, gv, live, dec_at, st, alarm, refresh):
    """-> new state. alarm(cause, text) and refresh(reason) are called at most once per reset."""
    st = dict(st or {})
    seen = gv.get("week_reset")
    for c in (seen, st.get("next")):                     # the reset the governor file shows now, or the one it showed before it rolled to the next week
        if isinstance(c, (int, float)) and c <= now and c > (st.get("past") or 0): st["past"] = c
    if isinstance(seen, (int, float)) and seen > now: st["next"] = seen
    reset = st.get("past")
    if not reset or live is None: return st
    if not (reset + AFTER_S <= now <= reset + UNTIL_S): return st
    ready, busy, lanes = live
    if ready < MIN_READY or lanes <= 0 or busy * 2 >= lanes or st.get("alarmed") == reset: return st
    c = cause(gv, dec_at, reset)
    why = {"stale AI governor decision": "the AI governor decision is older than the reset; a fresh step is started",
           "guard refusal": f"the guard stops the lanes ({gv.get('stop')})",
           "lanes not started": "the decision is fresh but the pass did not start lanes"}[c]
    st["alarmed"] = reset
    alarm(c, f"RAMP after the usage reset: {busy} of {lanes} lanes busy {(now - reset) / 60:.0f} min after the reset with {ready} ready issues. Cause: {c}: {why}. "
             "Fix: check the pass and the governor line; no config was changed")
    try: refresh("usage reset ramp")
    except Exception: pass
    return st

def _load():
    try: return json.loads((RUNS / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def run(now, gv, live, alarm, refresh, dec_at=None):
    """Watchdog hook: reads/writes .runs/ramp_check.json."""
    st = tick(now, gv, live, dec_at, _load(), alarm, refresh)
    try:
        RUNS.mkdir(exist_ok=True); (RUNS / STATE).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass
    return st
