"""#5498: a governor decision made without a usage reading (stale or missing) never ends at 0 lanes by itself: not held, not braked by the pace.
New code beside runner.py (#4912), which re-exports every name here (`from runner_noread import *`); runner's names are read through _R() at call time."""
import sys

def _R(): return sys.modules["runner"]

__all__ = ['no_reading', 'pace_step']

def no_reading(gv, g):
    """Pure: the decision marked `no_reading` and, unless the week gate stops it, never under the floor (a held 0 is lifted)."""
    gv = _R().week_gate({**gv, "no_reading": True}, g)
    if not gv["stop"]: gv["lanes"] = max(gv["lanes"], g["floor"])
    return gv

def pace_step(gv, now):
    """#1337: apply .runs/pace.json (written by the watchdog's pace_tick) to this decision; never raises, never sets a stop.
    #5498: with automatic lanes a decision made without a usage reading is never braked."""
    R = _R()
    if gv.get("no_reading") and R.auto_on(): return gv
    try:
        import pace
        return pace.apply(gv, pace.load(R.RUNS), now, R.override_on(now, gv.get("week_reset")))
    except Exception: return gv
