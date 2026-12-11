"""#3528 away switch (owner 11 Dec: "when I am away let the workers use the reserve and keep 2% for me").
`governor.py away on --for <hours>` / `away off` write .runs/away.json {until, reset, set}. While it is on:
  - the points kept for the owner are AWAY_KEPT (2) of the week in all, not the busy-day Friday/Saturday points (owner_days.py), so the budget and the lane plan have room at once;
  - no new worker starts when the week is at AWAY_STOP (98 %) or more (a stop, like the week stop).
It ends by itself at its end time or at the weekly reset (the reset known when it was turned on). Pure functions; file IO only in load()/save()/clear()."""
import json, os
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
NAME = "away.json"
AWAY_KEPT = 2.0        # points of the week kept for the owner while away
AWAY_STOP = 98.0       # no new worker at or above this week %
MAX_H = 24.0 * 14      # an away is at most two weeks (it also ends at the weekly reset)

def load(runs=None):
    try: d = json.loads((Path(runs or RUNS) / NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return d if isinstance(d, dict) else {}

def save(st, runs=None):
    p = Path(runs or RUNS); p.mkdir(parents=True, exist_ok=True)
    tmp = p / (NAME + ".tmp"); tmp.write_text(json.dumps(st), encoding="utf-8"); os.replace(tmp, p / NAME)

def turn_on(hours, now, week_reset=None, runs=None):
    """-> (ok, text). The end is now + hours, never after the weekly reset (when known)."""
    try: hours = float(hours)
    except (TypeError, ValueError): return False, "refused: --for <hours> is needed (an away always has an end)"
    if not (0 < hours <= MAX_H): return False, f"refused: hours must be above 0 and at most {MAX_H:g}"
    until = now + hours * 3600
    reset = float(week_reset) if week_reset and float(week_reset) > now else None
    if reset: until = min(until, reset)
    try: save({"until": until, "reset": reset, "set": now}, runs)
    except OSError as e: return False, f"refused: could not save ({e})"
    return True, "away on until " + _fmt(until) + (" (the weekly reset)" if reset and until == reset else "")

def turn_off(runs=None):
    try: (Path(runs or RUNS) / NAME).unlink()
    except FileNotFoundError: return True, "away was already off"
    except OSError as e: return False, f"refused: could not turn off ({e})"
    return True, "away off"

def end_of(st, now):
    """pure: the end of the away (epoch) or None when it is off or over."""
    try:
        u = float((st or {}).get("until") or 0)
        if st.get("reset"): u = min(u, float(st["reset"]))
        return u if u > now else None
    except (TypeError, ValueError, AttributeError): return None

def active(now, runs=None, st=None):
    return end_of(load(runs) if st is None else st, now) is not None

def margin(now, reset, kept=AWAY_KEPT):
    """pure: f(a, b) = the away points kept for the owner between a and b: AWAY_KEPT spread evenly over now..reset (0 without a reset)."""
    def f(a, b):
        if not reset or reset <= now: return 0.0
        lo, hi = max(float(a), now), min(float(b), float(reset))
        return kept * max(0.0, hi - lo) / (reset - now)
    return f

def stop_step(gv, now, runs=None):
    """pure-ish: while away and the week is at AWAY_STOP or more: a stop (no new worker). Never raises."""
    try:
        if not isinstance(gv, dict) or not active(now, runs): return gv
        w = gv.get("week_pct")
        if w is None or float(w) < AWAY_STOP: return gv
        why = f"away: week {float(w):.0f}% >= {AWAY_STOP:.0f}%: no new worker (2% stays for the owner)"
        return {**gv, "lanes": 0, "stop": True, "rule": "away stop", "why": why}
    except Exception: return gv

def line(now, fmt, runs=None):
    """one line for governor.py status ('' when off)."""
    e = end_of(load(runs), now)
    return f"  away: ON until {fmt(e)}: workers use the reserve, {AWAY_KEPT:g}% of the week stays for the owner, no new worker at {AWAY_STOP:g}%" if e else ""

def _fmt(t):
    import israel_time; return israel_time.fmt(t)
