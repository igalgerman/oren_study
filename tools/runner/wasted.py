"""#1756: wasted runs per day, read from .runs/stats.jsonl (runner events, no play data, no text).
A run = from an issue's `start` event to the next `start` (a restart), `blocked` or `parked` (dead / stuck / given up) or `merged` (good: not wasted).
Counts in the window: dead_or_blocked, parked, restarts; wasted_min = the minutes of the runs that did NOT end in a merge (each capped at 6 h).
The daily usage line shows `wasted-run minutes N (blocked B, parked P, restarts R)`; `unknown` when there is no stats file (never 0).
`python3 tools/runner/wasted.py [hours [until_epoch]]` prints the numbers now, with the window it counted (#2053)."""
import json, os, sys, time
from pathlib import Path

RUNS = Path(os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs")
CAP_S = 6 * 3600
END_BAD = ("blocked", "parked")

def compute(events, now=None, hours=24, until=None):
    """pure: stats events -> {blocked, parked, restarts, wasted_min, runs} for runs that ended in the `hours` h before `until` (default now); None when there are no events at all."""
    if not events: return None
    now = time.time() if now is None else now
    hi = now if until is None else until                  # #2053: an upper bound; the window is (hi - hours, hi]
    lo = hi - hours * 3600
    open_, out = {}, {"blocked": 0, "parked": 0, "restarts": 0, "wasted_min": 0, "runs": 0, "hours": hours, "until": until}
    secs = 0
    def close(ts, kind, n):
        nonlocal secs
        st = open_.pop(n, None)
        if st is None or ts < lo or ts > hi: return
        out["runs"] += 1
        if kind == "merged": return
        if kind in END_BAD: out[kind] += 1
        else: out["restarts"] += 1
        secs += min(max(ts - st, 0), CAP_S)
    for e in sorted((e for e in events if isinstance(e, dict) and isinstance(e.get("ts"), (int, float)) and e.get("issue") is not None), key=lambda e: e["ts"]):
        ev, n, ts = e.get("event"), e["issue"], e["ts"]
        if ev == "start":
            if n in open_: close(ts, "start", n)
            open_[n] = ts
        elif ev in END_BAD or ev == "merged": close(ts, ev, n)
    out["wasted_min"] = int(secs // 60)
    return out

def window(w):
    """#2053: the real window the numbers cover."""
    h = w.get("hours", 24); h = int(h) if float(h).is_integer() else h
    if w.get("until") is None: return f"last {h} h"
    return f"{h} h ending {time.strftime('%Y-%m-%d %H:%M', time.localtime(w['until']))}"

def text(w):
    if w is None: return "wasted-run minutes unknown"
    return f"wasted-run minutes {w['wasted_min']} (blocked {w['blocked']}, parked {w['parked']}, restarts {w['restarts']}; {window(w)})"

def read(now=None, runs=None, hours=24, until=None):
    """-> the numbers from the stats file, None when it is missing or empty. Never raises."""
    try:
        evs = []
        for l in (Path(runs or RUNS) / "stats.jsonl").read_text(encoding="utf-8").splitlines():
            try: evs.append(json.loads(l))
            except ValueError: pass
        return compute(evs, now, hours, until)
    except Exception: return None

if __name__ == "__main__":
    print(text(read(hours=float(sys.argv[1]) if len(sys.argv) > 1 else 24, until=float(sys.argv[2]) if len(sys.argv) > 2 else None)))
