"""#4543 (goal 1 of epic #1103): the highest count of counted GitHub calls (App and owner token: the log does not split them, so the number can only be too high) in any 2-hour window of the last 24 h, from `.runs/gh_rate.log`.
Prints `<N> calls in the busiest 2 h (goal <= 1230)`; exit 1 when N is over 1230, 0 otherwise, 2 for an unknown flag.
`--readers`: also the top 3 readers (grouped by script name, the part before `:`) by calls over the last 24 h (name and count; never play data).
Only the `readers:` group counts (the `304:` group is free, #1102). Usage: python3 tools/runner/gh_calls_2h.py [--readers] [--log FILE] [--now EPOCH]"""
import os, sys, time
from pathlib import Path
import budget as B

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
GOAL, WINDOW, SPAN = 1230, 2 * 3600, 24 * 3600

def _row(l):
    """One rate-log line -> (ts, {reader: calls}) or None. Only the `readers:` group, never the `304:` group."""
    try: t = float(l.split()[0])
    except (IndexError, ValueError): return None
    return t, B.readers_of(l)

def _rows(lines, now):
    return sorted((r for r in map(_row, lines) if r and now - SPAN <= r[0] <= now + 1), key=lambda r: r[0])

def peak(lines, now):
    """-> (highest call count of any 2-hour window ending at a log line of the last 24 h, {reader: calls} inside that window)."""
    rows, best, lo = _rows(lines, now), (0, {}), 0
    for hi, (t, _) in enumerate(rows):
        while rows[lo][0] <= t - WINDOW: lo += 1
        by = {}
        for _t, d in rows[lo:hi + 1]:
            for k, v in d.items(): by[k] = by.get(k, 0) + v
        if sum(by.values()) > best[0]: best = (sum(by.values()), by)
    return best

def top_readers(lines, now, n=3):
    """-> [(reader, calls)] the n readers with most calls over the last 24 h."""
    by = {}
    for _t, d in _rows(lines, now):
        for k, v in d.items():
            k = k.partition(":")[0]                      # governor:api, governor:pr -> governor (the name budget.allow uses)
            by[k] = by.get(k, 0) + v
    return sorted(by.items(), key=lambda kv: (-kv[1], kv[0]))[:n]

def main(argv):
    args, log, now, show = list(argv), RUNS / "gh_rate.log", time.time(), False
    try:
        while args:
            a = args.pop(0)
            if a == "--readers": show = True
            elif a == "--log": log = Path(args.pop(0))
            elif a == "--now": now = float(args.pop(0))
            else: raise ValueError(a)
    except (ValueError, IndexError):
        print(__doc__.strip().splitlines()[-1], file=sys.stderr); return 2
    try: lines = log.read_text(encoding="utf-8").splitlines()
    except OSError: lines = []
    n = peak(lines, now)[0]
    print(f"{n} calls in the busiest 2 h (goal <= {GOAL})")
    if show:
        for k, v in top_readers(lines, now): print(f"  {k} {v}")
    return 1 if n > GOAL else 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
