#!/usr/bin/env python3
"""#5527: where the time went in the last runner passes, killed ones included. `python3 tools/runner/pass_times.py [N]` (default 5) reads .runs/pass_steps.log."""
import re, sys
from pathlib import Path
import passlog as PL

def passes(runs=None):
    """-> [{start, head, steps: [(name, seconds, calls, call_s)], open: [names begun and not done], notes, ended}] oldest first."""
    try: text = (Path(runs or PL.runs()) / PL.FILE).read_text(encoding="utf-8", errors="replace")
    except OSError: return []
    out, live = [], {}
    for line in text.splitlines():
        m = re.match(r"(\S+ \S+) p(\d+) (.*)", line)
        if not m: continue
        at, pid, body = m.groups()
        if body.startswith("start"):
            live[pid] = {"start": at, "head": body[5:].strip(" |"), "steps": [], "open": [], "notes": [], "ended": False}
            out.append(live[pid]); continue
        p = live.get(pid)
        if not p: continue
        d = re.match(r"done (.*): ([\d.]+) s, gh/git (\d+) calls ([\d.]+) s", body)
        if d:
            if d[1] in p["open"]: p["open"].remove(d[1])
            p["steps"].append((d[1], float(d[2]), int(d[3]), float(d[4])))
        elif body.startswith("begin "): p["open"].append(body[6:])
        elif body == "end": p["ended"] = True
        else: p["notes"].append(body)
    return out

def stuck_step(runs=None):
    """What the last pass was doing if it has not ended (for the idle alarm), else ''."""
    p = (passes(runs) or [None])[-1]
    if not p or p["ended"]: return ""
    return "last pass not finished" + (f", in step '{p['open'][-1]}'" if p["open"] else "")

def main(argv):
    n = int(argv[0]) if argv else 5
    got = passes()[-n:]
    if not got: print("no pass logged yet"); return 0
    for p in got:
        total = sum(s for name, s, _, _ in p["steps"] if name != "fill")      # 'fill' holds the per-pick steps: not counted twice
        how = "ended" if p["ended"] else "NOT FINISHED" + (f" in step '{p['open'][-1]}'" if p["open"] else "")
        print(f"{p['start']}  {how}  ({total:.0f} s in logged steps)  {p['head']}")
        for name, s, calls, call_s in p["steps"]: print(f"    {name} {s:.1f} s ({calls} calls {call_s:.1f} s)")
        for t in p["notes"]: print(f"    - {t}")
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
