"""#1756: wasted runs per day, read from .runs/stats.jsonl (runner events, no play data, no text).
A run = from an issue's `start` event to the next `start` (a restart), `blocked` or `parked` (dead / stuck / given up) or `merged` (good: not wasted).
Counts in the window: dead_or_blocked, parked, restarts; wasted_min = the minutes of the runs that did NOT end in a merge (each capped at 6 h).
#4639: `causes` = minutes per cause (sum = wasted_min), one cause per wasted run, `unexplained` when no event explains it; the line adds `top cause: X NN%`.
The daily usage line shows `wasted-run minutes N (blocked B, parked P, restarts R)`; `unknown` when there is no stats file (never 0).
`python3 tools/runner/wasted.py [hours [until_epoch]]` prints the numbers now, with the window it counted (#2053)."""
import json, os, sys, time
from pathlib import Path

RUNS = Path(os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parent / ".runs")
CAP_S = 6 * 3600
END_BAD = ("blocked", "parked")
# #4639: the cause of a wasted run = the first of these found among the events between its start and its end
CAUSES = (("send-back after review", ("review_fix", "red_escalated", "rereview")),
          ("merge conflict resolve", ("resolve", "resolve_done")),
          ("waiting", ("waiting", "wait_save", "wait_resume")),
          ("ended with no merge", ("ended", "worker_done", "fix_done")))

def cause_of(kind, seen):
    """one cause per wasted run: a recognised event between start and end, else a plain restart (nothing in between), else `unexplained`."""
    for name, evs in CAUSES:
        if seen & set(evs): return name
    return "restart, nothing in between" if kind == "start" and not seen else "unexplained"

def compute(events, now=None, hours=24, until=None):
    """pure: stats events -> {blocked, parked, restarts, wasted_min, runs} for runs that ended in the `hours` h before `until` (default now); None when there are no events at all."""
    if not events: return None
    now = time.time() if now is None else now
    hi = now if until is None else until                  # #2053: an upper bound; the window is (hi - hours, hi]
    lo = hi - hours * 3600
    open_, out = {}, {"blocked": 0, "parked": 0, "restarts": 0, "wasted_min": 0, "runs": 0, "hours": hours, "until": until, "causes": {}, "top_cause": None}
    secs, by = 0, {}
    def close(ts, kind, n):
        nonlocal secs
        st, seen = open_.pop(n, (None, None))
        if st is None or ts < lo or ts > hi: return
        out["runs"] += 1
        if kind == "merged": return
        if kind in END_BAD: out[kind] += 1
        else: out["restarts"] += 1
        d = min(max(ts - st, 0), CAP_S); secs += d
        c = cause_of(kind, seen); by[c] = by.get(c, 0) + d
    for e in sorted((e for e in events if isinstance(e, dict) and isinstance(e.get("ts"), (int, float)) and e.get("issue") is not None), key=lambda e: e["ts"]):
        ev, n, ts = e.get("event"), e["issue"], e["ts"]
        if ev == "start":
            if n in open_: close(ts, "start", n)
            open_[n] = (ts, set())
        elif ev in END_BAD or ev == "merged": close(ts, ev, n)
        elif n in open_: open_[n][1].add(ev)
    out["wasted_min"] = total = int(secs // 60)
    mins = {c: int(v // 60) for c, v in by.items()}           # whole minutes per cause; the leftover minutes go to the largest remainders, so the sum is exactly wasted_min
    for c in sorted(by, key=lambda c: (by[c] % 60, by[c]), reverse=True)[:max(total - sum(mins.values()), 0)]: mins[c] += 1
    out["causes"] = {c: m for c, m in sorted(mins.items(), key=lambda kv: -kv[1]) if m > 0}
    if out["causes"] and total: out["top_cause"] = next(iter(out["causes"]))
    return out

def window(w):
    """#2053: the real window the numbers cover."""
    h = w.get("hours", 24); h = int(h) if float(h).is_integer() else h
    if w.get("until") is None: return f"last {h} h"
    return f"{h} h ending {time.strftime('%Y-%m-%d %H:%M', time.localtime(w['until']))}"

def text(w):
    if w is None: return "wasted-run minutes unknown"
    top = f"; top cause: {w['top_cause']} {round(100 * w['causes'][w['top_cause']] / w['wasted_min'])}%" if w.get("top_cause") and w["wasted_min"] else ""      # #4639
    return f"wasted-run minutes {w['wasted_min']} (blocked {w['blocked']}, parked {w['parked']}, restarts {w['restarts']}; {window(w)}{top})"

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
