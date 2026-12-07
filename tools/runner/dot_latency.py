#!/usr/bin/env python3
"""#2739 Time to a SUBSTANTIVE answer of a dot request. Each roy_req record keeps `stages` {stage: time}: sent (Slack ts), received (bridge), queued (handed to the inspector),
assigned (first receipt / ETA / blocked reply: someone owns it), answered (an `ok` with text, or `no`). A receipt, ETA or blocked reply never counts as answered.
 - tick(br): a request with no answered stage after LIMIT_S ([dot_waits] substantive_min, default 30) raises ONE alarm to the inspector naming the request id and who holds it (ids only, never the text).
 - report(roy, now): per request, the stage where it waited longest (finished) or is waiting now (open); `python3 tools/runner/dot_latency.py report [state.json]` prints it.
No new role or agent: the holder is named from the stage ("the bridge", "the inspector", "the executor")."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import dot_waits as W

LIMIT_S = W.SUBSTANTIVE_S
ORDER = ("sent", "received", "queued", "assigned", "answered")

def stamp(rec, stage, t):
    """First time wins. -> True when it was set now."""
    st = rec.setdefault("stages", {})
    if stage in st: return False
    st[stage] = float(t); return True

def is_answered(rec): return "answered" in (rec.get("stages") or {})

def holder(rec):
    st = rec.get("stages") or {}
    return "the executor" if "assigned" in st else "the inspector" if "queued" in st else "the bridge"

def late(roy, now, limit=None):
    limit = LIMIT_S if limit is None else limit
    return [rid for rid, r in roy.items() if isinstance(r, dict) and (r.get("stages") or {}).get("received") is not None and not is_answered(r)
            and not r.get("slow_alarmed") and now - r["stages"]["received"] > limit]

def tick(br):
    """One alarm per request that waits past the limit. -> the ids alarmed."""
    now = br.clock(); ids = late(br.roy, now)
    for rid in ids:
        r = br.roy[rid]
        if br.send("inspector", f"DOT SLOW ANSWER (#2739): request {rid} has no substantive answer after {int((now - r['stages']['received']) // 60)} min "
                                f"(a receipt or ETA does not count); it waits with {holder(r)}.") == 0: r["slow_alarmed"] = True
    return [i for i in ids if br.roy[i].get("slow_alarmed")]

def _stages(rec):
    st = rec.get("stages") or {}
    return [(k, st[k]) for k in ORDER if k in st]

def report(roy, now):
    """One line per request: the stage it waited longest in (done) or is waiting in (open). Ids and numbers only."""
    lines = []
    for rid, r in sorted(roy.items()):
        s = _stages(r) if isinstance(r, dict) else []
        if len(s) < 2: continue
        gaps = [(f"{a}->{b}", tb - ta) for (a, ta), (b, tb) in zip(s, s[1:])]
        if is_answered(r):
            name, sec = max(gaps, key=lambda g: g[1]); lines.append(f"{rid}: answered in {int((s[-1][1] - s[0][1]) // 60)} min, longest wait {name} {int(sec)} s")
        else:
            lines.append(f"{rid}: waiting {int((now - s[-1][1]) // 60)} min after {s[-1][0]} (holder: {holder(r)})")
    return "\n".join(lines) or "no timed requests"

if __name__ == "__main__":
    import time
    if len(sys.argv) >= 2 and sys.argv[1] == "report":
        doc = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")) if len(sys.argv) > 2 else {}
        print(report(doc.get("roy_req", doc), time.time()))
    else: print(__doc__); sys.exit(2)
