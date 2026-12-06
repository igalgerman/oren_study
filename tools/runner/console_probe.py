"""#2642 console probe + D1 rows-read alarm (a watchdog tick, NO model). After the D1 reset the owner must not depend on a note.
PROBE: at 02:05 and 03:00 Israel, GET the console read endpoint (/api/console/cmds?queued=1) with the read key from the console json, and push ONE
line (HTTP code, seconds) through owner_push.send (console card -> Slack and Dot). After 03:00 it probes hourly until it has answered 200 twice that day.
Idle alarm: a slot first seen 30 min or more late -> ONE 'probe missed' alarm for that slot.
D1: hourly, rows_read of the last hour (tools/d1_meter.py, read-only token of #2635); over HOURLY_LIMIT (5M a day is about 208000 an hour) -> alarm.
No token saved -> one log line, no push. The key and the token are never printed, logged or pushed; no play data.
State: .runs/console_probe.json."""
import json, os, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import israel_time as IT

SLOTS = ((2, 5), (3, 0))      # Israel clock
LATE_S = 1800
HOURLY_S = 3600
HOURLY_LIMIT = 150000
PATH = "/api/console/cmds?queued=1"

def _load(path):
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
def _save(path, st):
    try: Path(path).parent.mkdir(parents=True, exist_ok=True); Path(path).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass

def hour_rows():
    import d1_meter
    r = d1_meter.read_meter(window=3600)
    return r

def _probe(c, http, send, st, now, label):
    t0 = time.monotonic()
    try: code = (http("GET", c["url"].rstrip("/") + PATH, c.get("read_key") or "") or (0,))[0]
    except Exception: code = 0
    secs = time.monotonic() - t0
    ok = code == 200
    st["ok200"] = st.get("ok200", 0) + (1 if ok else 0)
    st["last"] = now
    send(f"Console probe {label}: " + (f"ok, HTTP 200, {secs:.1f}s" if ok else f"FAILED, HTTP {code or 'no answer'}, {secs:.1f}s"))

def tick(now=None, c=None, http=None, send=None, log=None, path=None, meter=None):
    """One watchdog pass. Never calls a model; returns None."""
    now = time.time() if now is None else now
    if c is None and http is None:
        import console_mirror as CM; c = CM.conf()
    if http is None: import console_mirror as CM; http = CM.http
    if send is None: import owner_push; send = owner_push.send
    if log is None: import console_mirror as CM; log = lambda m: CM.log("probe: " + m)
    import runner as R
    path = path or R.RUNS / "console_probe.json"
    il = IT.now_il(now); day = il.strftime("%Y-%m-%d"); mins = il.hour * 60 + il.minute
    st = _load(path)
    if st.get("day") != day: st = {"day": day, "d1": st.get("d1", 0)}
    due = [(h, m) for h, m in SLOTS if mins >= h * 60 + m and f"{h:02d}:{m:02d}" not in st.get("fired", [])]
    if due and c is None:
        for h, m in due: st.setdefault("fired", []).append(f"{h:02d}:{m:02d}")
        send("Console probe: no console configured, cannot probe"); log("no console configured"); _save(path, st); return None
    if c:
        for h, m in due:
            label = f"{h:02d}:{m:02d}"; st.setdefault("fired", []).append(label)
            if mins - (h * 60 + m) >= LATE_S // 60: send(f"Console probe {label} missed (first looked at {il.strftime('%H:%M')}), probing now")
            _probe(c, http, send, st, now, label); log(f"probe {label} done")
        last_slot = SLOTS[-1][0] * 60 + SLOTS[-1][1]
        if not due and mins >= last_slot and st.get("ok200", 0) < 2 and now - st.get("last", 0) >= HOURLY_S and len(st.get("fired", [])) == len(SLOTS):
            _probe(c, http, send, st, now, il.strftime("%H:%M") + " retry"); log("probe retry done")
    if now - st.get("d1", 0) >= HOURLY_S:
        st["d1"] = now
        r = (meter or hour_rows)()
        if r is None: log("D1 rows_read skipped: no token saved or no answer")
        else:
            log(f"D1 rows_read last hour: {r[0]}")
            if r[0] > HOURLY_LIMIT: send(f"D1 ALARM: rows_read last hour {r[0]} is over {HOURLY_LIMIT} (5M a day is about 208000 an hour)")
    _save(path, st)
    return None
