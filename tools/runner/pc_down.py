#!/usr/bin/env python3
"""#3564 PC-off detection: ONE mechanism. The watchdog writes a heartbeat stamp (.runs/pc_heartbeat, one epoch) every tick (~1 min).
`check(now)` compares it with now: down > 10 min -> ONE journal event `pc_down` (start, end, minutes, Israel time), saved as a gap in
.runs/pc_down.json (a gap is never recorded twice, so the next start writes nothing). Everything that measures time then asks the gaps:
  up_age(since, now, gaps)  an age that does not count the downtime (STUCK run, HEALTH silent, PR waits, owner-card age, console sync)
  up_hours(a, b, gaps)      hours the PC was up (the governor's pace counts only these; the hours left to the weekly reset stay wall-clock)
  missed_due(epoch, gaps)   a Due time that fell inside a gap ("missed during PC off")
  (the console gets the gaps as `pc_off` from journal_view and draws them as 'PC off')
On other machines a gap is journaled as `watchdog_outage` and wall-clock timers keep counting.
Pure functions take `gaps` = [(start, end)]; only load/check/beat touch files. No play data, no model, no network."""
import atomic_io as AW
import json, os, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
IS_PC = os.name == "nt"
MIN_DOWN_S = 600
KEEP_S = 8 * 86400

def _il(t):
    try:
        import israel_time as IT
        return IT.now_il(t).strftime("%Y-%m-%d %H:%M")
    except Exception: return time.strftime("%Y-%m-%d %H:%M", time.gmtime(t))

def gap_event():
    return "pc_down" if IS_PC else "watchdog_outage"

def line(start, end):
    label = "PC asleep" if IS_PC else "Watchdog outage"
    return f"{label} from {_il(start)} to {_il(end)} (Israel time), {int((end - start) / 60)} min"

def load(runs=None):
    """-> [(start, end)] of Windows PC sleep gaps, oldest first. Never raises."""
    if not IS_PC: return []
    try:
        d = json.loads((Path(runs or RUNS) / "pc_down.json").read_text(encoding="utf-8"))
        return sorted((float(g["start"]), float(g["end"])) for g in d.get("gaps", []))
    except (OSError, ValueError, KeyError, TypeError): return []

def _save(gaps, runs):
    p = Path(runs) / "pc_down.json"
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        AW.write_text(p, json.dumps({"gaps": [{"start": s, "end": e} for s, e in gaps]}))
    except OSError: pass

def overlap(a, b, gaps):
    """seconds of [a, b] inside a gap."""
    return sum(max(0.0, min(b, e) - max(a, s)) for s, e in gaps or [] if b > a)

def up_age(since, now, gaps):
    """age in seconds that does not count the downtime (its clock starts again at the end of the gap)."""
    return max(0.0, now - since - overlap(since, now, gaps))

def up_hours(a, b, gaps):
    return max(0.0, b - a - overlap(a, b, gaps)) / 3600

def missed_due(epoch, gaps):
    return any(s <= epoch <= e for s, e in gaps or [])

def last_end(gaps): return max((e for _, e in gaps or []), default=0.0)

def beat(now=None, runs=None):
    try:
        runs = Path(runs or RUNS); runs.mkdir(parents=True, exist_ok=True)
        (runs / "pc_heartbeat").write_text(str(int(time.time() if now is None else now)), encoding="utf-8")
    except OSError: pass

def beat_guarded(now=None, runs=None):
    """#3651: the beat of the background beater. Writes the stamp only while it is fresh (<= MIN_DOWN_S old); after a real sleep the
    stamp is old, so it is left alone and the next check() records the gap (a beater that woke first must not hide it)."""
    now = time.time() if now is None else now
    runs = Path(runs or RUNS)
    try: last = float((runs / "pc_heartbeat").read_text(encoding="utf-8").strip())
    except (OSError, ValueError): last = None
    if last is not None and now - last > MIN_DOWN_S: return False
    beat(now, runs); return True

_beater = globals().get("_beater")      # #5690: survives a reload (else a second endless thread starts)
def start_beater(interval=30, runs=None):
    """#3651: a daemon thread beats every `interval` s, so a slow watchdog step (up to 778 s) cannot age the stamp; a real sleep stops it too.
    Idempotent. -> the thread."""
    import threading
    global _beater
    if _beater is not None and _beater.is_alive(): return _beater
    stop = threading.Event()
    def run():
        while not stop.wait(interval):   # Event.wait, not time.sleep: tests patch time.sleep to a no-op and the thread would spin
            try: beat_guarded(runs=runs)
            except Exception: pass
    _beater = threading.Thread(target=run, name="pc_beater", daemon=True); _beater.start()
    return _beater

def drop(start, end, runs=None):
    """#3651: remove the recorded gaps that overlap [start, end] (false gaps); -> how many were removed. CLI: pc_down.py drop <start> <end> (epochs)."""
    runs = Path(runs or RUNS); gaps = load(runs)
    keep = [g for g in gaps if not (g[0] < end and g[1] > start)]
    if len(keep) != len(gaps): _save(keep, runs)
    return len(gaps) - len(keep)

def check(now=None, runs=None, journal=True):
    """The start check (and every tick). -> the new gap (start, end) when the PC was off more than 10 min and this gap is new, else None. Then beats."""
    now = time.time() if now is None else now
    runs = Path(runs or RUNS)
    try: last = float((runs / "pc_heartbeat").read_text(encoding="utf-8").strip())
    except (OSError, ValueError): last = None
    beat(now, runs)
    if last is None or now - last <= MIN_DOWN_S: return None
    if IS_PC:
        gaps = load(runs)
        if any(abs(s - last) < 120 for s, _ in gaps): return None
        _save([g for g in gaps if g[1] > now - KEEP_S] + [(last, now)], runs)
    if journal:
        try:
            import factory_journal as J
            J.append(source="watchdog", event=gap_event(), severity="warn", runs=runs, ts=now,
                     detail={"start": _il(last), "end": _il(now), "minutes": int((now - last) / 60), "line": line(last, now)})
        except Exception: pass
    return (last, now)

def note(gap):
    s, e = gap
    if not IS_PC: return line(s, e)
    return f"PC was off {int((e - s) / 60)} min ({line(s, e)}), timers and budget adjusted."

if __name__ == "__main__":
    import sys
    if len(sys.argv) == 4 and sys.argv[1] == "drop": print("dropped", drop(float(sys.argv[2]), float(sys.argv[3])))
    else: print("usage: pc_down.py drop <start_epoch> <end_epoch>"); sys.exit(2)
