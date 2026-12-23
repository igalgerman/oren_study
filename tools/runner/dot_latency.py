#!/usr/bin/env python3
"""#2739 Time to a SUBSTANTIVE answer of a dot request. Each roy_req record keeps `stages` {stage: time}: sent (Slack ts), received (bridge), queued (handed to the inspector),
assigned (first receipt / ETA / blocked reply: someone owns it), answered (an `ok` with text, or `no`). A receipt, ETA or blocked reply never counts as answered.
 - tick(br): a request with no answered stage after LIMIT_S ([dot_waits] substantive_min, default 30) raises ONE alarm to the inspector naming the request id and who holds it (ids only, never the text).
 - wake_count(roy, now, days): #4380 how many inspector wakes (and requests) this alarm caused; `python3 tools/runner/dot_latency.py wakes [state.json] [days]`.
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

BY = ("script", "answerer", "worker", "inspector")
DAY_S = 86400

def set_by(rec, by):
    """#3355 who gave the real answer; first one wins; only once the request is answered. An unknown word counts as the inspector."""
    if "by" in rec or not is_answered(rec): return
    rec["by"] = by if by in BY else "inspector"

def daily_line(roy, now, since):
    """#3355 requests answered in [since, now]: count, share answered without the inspector, median minutes received->answered. Counts and times only."""
    done = []
    for r in roy.values():
        st = stages_of(r) if isinstance(r, dict) else {}
        if "answered" in st and since <= st["answered"] <= now: done.append((r.get("by") or "inspector", st["answered"] - st.get("received", st.get("sent", st["answered"]))))
    n = len(done)
    if not n: return "dot requests answered: 0 requests"
    share = round(100 * sum(1 for b, _ in done if b != "inspector") / n)
    t = sorted(x for _, x in done); med = (t[(n - 1) // 2] + t[n // 2]) / 2
    return f"dot requests answered: {n} requests, {share}% without the inspector, median {int(med // 60)} min"

def daily(br):
    """Once per DAY_S: log the line (never the text). -> the line or ''."""
    now = br.clock(); st = br.state.setdefault("latency_daily", {})
    if "at" not in st: st["at"] = now; return ""
    if now - st["at"] < DAY_S: return ""
    line = daily_line(br.roy, now, st["at"]); st["at"] = now; br.outlog("dot daily (#3355) " + line); return line

def is_answered(rec): return "answered" in stages_of(rec)

def holder(rec):
    st = stages_of(rec)
    return "the executor" if "assigned" in st else "the inspector" if "queued" in st else "the bridge"

def late(roy, now, limit=None):
    limit = LIMIT_S if limit is None else limit
    return [rid for rid, r in roy.items() if isinstance(r, dict) and (r.get("stages") or {}).get("received") is not None and not is_answered(r)
            and not r.get("slow_alarmed") and now - r["stages"]["received"] > limit]

def tick(br):
    """ONE digest line per tick for all requests past the limit (alarm_gap_min spirit: a burst is one line). -> the ids alarmed."""
    now = br.clock(); ids = late(br.roy, now)
    if not ids: return []
    parts = "; ".join(f"{rid} ({int((now - br.roy[rid]['stages']['received']) // 60)} min, with {holder(br.roy[rid])})" for rid in ids[:8])
    if br.send("inspector", f"DOT SLOW ANSWER (#2739): {len(ids)} request{'s' if len(ids) != 1 else ''} with no substantive answer (a receipt or ETA does not count): {parts}.") != 0: return []
    for rid in ids: br.roy[rid]["slow_alarmed"] = now      # #4380 the alarm time (truthy): wake_count reads it
    return ids

def wake_count(roy, now, days=7):
    """#4380 inspector wakes by this alarm in the last `days` days: one per tick send (requests alarmed in the same tick share one time). Counts only; a flag from before #4380 (True) has no time and is skipped."""
    ts = [r["slow_alarmed"] for r in roy.values() if isinstance(r, dict) and type(r.get("slow_alarmed")) in (int, float) and now - days * DAY_S <= r["slow_alarmed"] <= now]
    return {"wakes": len(set(ts)), "requests": len(ts)}

def stages_of(rec):
    """The stage dict; a record from before #2739 has none: fall back to what it already holds (ts = sent, at = received, state_at = answered when state == answered)."""
    st = dict(rec.get("stages") or {})
    if not st:
        try: st["sent"] = float(rec["ts"])
        except (KeyError, TypeError, ValueError): pass
        if isinstance(rec.get("at"), (int, float)): st["received"] = float(rec["at"])
        if rec.get("state") == "answered" and isinstance(rec.get("state_at"), (int, float)): st["answered"] = float(rec["state_at"])
    return st

def _stages(rec):
    st = stages_of(rec)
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
    elif len(sys.argv) >= 2 and sys.argv[1] == "wakes":      # #4380 `python3 tools/runner/dot_latency.py wakes [state.json] [days]`
        doc = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")) if len(sys.argv) > 2 else {}
        print(wake_count(doc.get("roy_req", doc), time.time(), int(sys.argv[3]) if len(sys.argv) > 3 else 7))
    else: print(__doc__); sys.exit(2)
