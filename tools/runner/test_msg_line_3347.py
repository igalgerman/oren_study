"""#3347: the nightly MSG line: messages sent by kind (24 h), replies missing, raw sends, plus a 7-day check. Counts only, never text. Fake journal events."""
import os; os.environ["OREN_TEST"] = "1"
import json, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
runs = Path(tempfile.mkdtemp()); os.environ["RUNNER_RUNS"] = str(runs)
import msg_line as M, factory_journal as J
now = 1_800_000_000.0
def ev(kind, ago_h=1, rc=0, frm="a", to="b"): J.append("messages", "msg_sent", "info", detail={"from": frm, "to": to, "kind": kind, "id": "m1", "rc": rc}, ts=now - ago_h * 3600)
for k in ("ASK", "ASK", "RESULT", "ALARM"): ev(k)
ev("ASK", ago_h=30)                       # older than 24 h: not counted today
(runs / "msg_open.json").write_text(json.dumps({"open": {"m1": {"from": "a", "to": "b", "kind": "ASK", "at": now - 7200},
    "m2": {"from": "a", "to": "b", "kind": "TASK", "at": now - 7200, "waits_owner": True},
    "m3": {"from": "a", "to": "b", "kind": "ASK", "at": now - 60}}}), encoding="utf-8")        # m1 missing; m2 waits on owner; m3 too young
d = M.day(runs, now, raw=3)
assert d == {"sent": {"ASK": 2, "RESULT": 1, "ALARM": 1}, "missing": 1, "raw": 3}, d
line = M.night_line(runs, now, raw=3)
assert line.startswith("MSG") and "ASK 2" in line and "replies missing 1" in line and "raw sends 3" in line and "7d" in line, line
assert "m1" not in line and "a>b" not in line                      # counts only
assert "raw sends ?" in M.night_line(runs, now, raw=None)                 # counter unavailable: unknown, never 0
# 7-day check: after 7 daily rows the top remaining cause is named; before that, "collecting"
assert "collecting 1/7" in line, line
for i in range(1, 7): M.night_line(runs, now + i * 86400, raw=i)
l7 = M.night_line(runs, now + 7 * 86400, raw=0)
assert "7d ready" in l7 and "top=raw" in l7, l7                    # raw total 1+..+6+3 beats missing
assert M.night_line(runs, now + 7 * 86400 + 5, raw=0).count("7d ready") == 1   # same day twice: one row, not two
# real flow (review fix): msg.send + msg.tick past ALARM_S marks done_at+alarmed; still counted missing. Answered in the journal: not counted.
import msg as G
r2 = Path(tempfile.mkdtemp()); n0 = 1_900_000_000.0; ok = lambda *a, **k: (0, "")
m = G.send("a", "b", "ASK", "q", runs=r2, hc=ok, now=n0)["id"]
assert G.tick(r2, lambda *a: {"rc": 0}, now=n0 + 31 * 60) == [m]
assert M.day(r2, n0 + 2 * 3600, raw=0)["missing"] == 1
r3 = Path(tempfile.mkdtemp()); m = G.send("a", "b", "ASK", "q", runs=r3, hc=ok, now=n0)["id"]
J.append("messages", "msg_sent", "info", detail={"from": "b", "to": "a", "kind": "ANSWER", "id": "x", "re": m, "rc": 0}, ts=n0 + 600, runs=r3)
G.tick(r3, lambda *a: {"rc": 0}, now=n0 + 31 * 60)
assert M.day(r3, n0 + 2 * 3600, raw=0)["missing"] == 0
print("ok #3347 msg line")
