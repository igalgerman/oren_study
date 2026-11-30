"""#1333 daily usage report line: five measures, unknown (never 0) for a missing source, works while frozen, never changes a governor
decision, switch usage_report=false. Run: python3 tools/runner/test_usage_report.py"""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import json, time
from pathlib import Path
import usage_report as U

NOW = 1_800_000_000
H = 3600
hist = [{"at": NOW - 24 * H + i * H, "week": 40 + i * 0.5, "busy": 2} for i in range(25)]   # +12 pts in 24 h, 2 busy for 24 h
sess = [{"ts": NOW - H, "event": "Stop", "session": "a", "role": "orchestrator", "tokens": 300, "context": 50, "origin": "local"},
        {"ts": NOW - H, "event": "Stop", "session": "b", "role": "#7", "tokens": 700, "context": 80, "origin": "cloud"},
        {"ts": NOW - H, "event": "SessionStart", "session": "a", "role": "orchestrator", "tokens": 0, "context": 20000, "origin": "local"},
        {"ts": NOW - H, "event": "SessionStart", "session": "b", "role": "#7", "tokens": 0, "context": 10000, "origin": "cloud"}]
m = U.measures(hist, sess, NOW)
assert m["week_pts"] == 12 and m["pts_per_busy_h"] == 0.25 and m["control_share"] == 30.0 and m["prompt_size"] == 15000 and m["local_per_pt"] == 25.0, m
l = U.line(m, NOW)
assert "12.0/14" in l and "0.25" in l and "30%" in l and "15k" in l and "unknown" not in l, l

# missing sources: unknown, never zero
m0 = U.measures([], [], NOW); l0 = U.line(m0, NOW)
assert all(v is None for v in m0.values()) and l0.count("unknown") == 5 and " 0" not in l0.replace("0:00", ""), l0
mh = U.measures(hist, [], NOW); assert mh["week_pts"] == 12 and mh["control_share"] is None and mh["prompt_size"] is None and mh["local_per_pt"] is None

# frozen runner: busy 0 in samples -> per busy hour unknown, the rest still reported
fz = [{"at": h["at"], "week": h["week"], "busy": 0} for h in hist]
mf = U.measures(fz, sess, NOW); assert mf["pts_per_busy_h"] is None and mf["week_pts"] == 12

# tick: writes the file once a day, sends the line, switch off, never raises, touches no governor file
runs = Path(RUNS); (runs / "usage_hist.jsonl").write_text("".join(json.dumps(h) + "\n" for h in hist))
(runs / "usage_sessions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in sess))
(runs / "governor.json").write_text('{"lanes": 3}'); before = (runs / "governor.json").read_text()
sent = []
assert U.tick(sent.append, now=NOW, enabled=False) is None and not sent and not (runs / "usage_report.txt").exists()
assert U.tick(sent.append, now=NOW) and len(sent) == 1 and (runs / "usage_report.txt").read_text().strip().endswith(sent[0].split("\n")[-1])
assert U.tick(sent.append, now=NOW + H) is None and len(sent) == 1       # once a day
assert U.tick(sent.append, now=NOW + 25 * H) and len(sent) == 2
assert (runs / "governor.json").read_text() == before and {p.name for p in runs.iterdir()} >= {"usage_report.txt", "usage_report.json"}
(runs / "usage_hist.jsonl").write_text("garbage\n{bad"); (runs / "usage_report.json").unlink(); U.tick(sent.append, now=NOW + 60 * H)   # no raise
print("ok")
