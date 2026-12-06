#!/usr/bin/env python3
"""#2470: the offline governor replay: both columns, expected numbers on a synthetic history, live files untouched, nothing sent to GitHub but one line."""
import os, tempfile
os.environ["OREN_TEST"] = "1"
RUNS_DIR = tempfile.mkdtemp(prefix="runs-replay-"); os.environ["RUNNER_RUNS"] = RUNS_DIR
import json, sys, time, hashlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import governor_replay as GR, runner

# a synthetic history: 6 hours of 10-minute samples, week 40% -> 46%, 3 lanes busy, the 5h bucket low; a weekly reset 100 h away
base = 1_800_000_000.0 - (1_800_000_000.0 % 86400) + 6 * 3600       # a fixed morning (UTC midnight + 6 h)
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(t))
hist = []
for i in range(37):
    t = base + i * 600
    wk = 40 + i * 6 / 36
    hist.append({"at": t, "pct": 20.0, "week": wk, "busy": 3, "lanes": 3, "stages": 0, "wlanes": 3,
                 "buckets": [{"kind": "five_hour", "pct": 20, "reset": iso(t + 3 * 3600)}, {"kind": "seven_day", "pct": wk, "reset": iso(base + 100 * 3600)}]})
runs = Path(RUNS_DIR); (runs / "usage_hist.jsonl").write_text("".join(json.dumps(h) + "\n" for h in hist), encoding="utf-8")
now = hist[-1]["at"] + 60
hist_file = runs / "usage_hist.jsonl"
before = hashlib.sha256(hist_file.read_bytes()).hexdigest()
gov_cfg_before = dict(runner.GOV)

# the replay of one rule: lanes come from the real pure governor
cur = GR.replay(hist)
assert len(cur) == len(hist) and all(isinstance(r["allowed"], int) for r in cur), cur[:2]
cap1 = GR.replay(hist, {"ceiling": 1})
assert max(r["allowed"] for r in cap1) <= 1 and max(r["allowed"] for r in cur) >= 2, (max(r["allowed"] for r in cap1), max(r["allowed"] for r in cur))

with tempfile.TemporaryDirectory() as home:
    rc, out = GR.run(["--days", "2", "--set", "ceiling=1"], now=now, runs=runs, home=home)
    assert rc == 0, out
    lines = out.splitlines()
    head = next(l for l in lines if l.startswith("day "))
    assert "allowed-now" in head and "allowed-new" in head and "idle-lane-h-now" in head and "idle-lane-h-new" in head, head
    row = [l for l in lines if l[:2] == "20" and l[4] == "-"]
    assert len(row) >= 1, out
    cols = row[0].split()
    old_a, new_a, running = float(cols[4]), float(cols[5]), float(cols[2])
    assert running == 3.0 and new_a <= 1.0 and old_a > new_a, cols          # the candidate (ceiling 1) allows fewer lanes than the current rule
    assert float(cols[7]) >= 0 and float(cols[8]) == 0.0 and float(cols[7]) >= float(cols[8]), cols   # ceiling 1 under 3 running: no idle lanes
    assert abs(float(cols[6]) - 5.83) < 0.1, cols                              # week burn 40 -> 46
    # the report is written to the private data folder; stdout ends with the one-line conclusion, no per-day numbers in it
    rep = list((Path(home) / "governor_replay").glob("*.txt"))
    assert len(rep) == 1 and "allowed-new" in rep[0].read_text(encoding="utf-8")
    concl = [l for l in lines if l.startswith("Governor replay (")][-1]
    assert "fewer on 1" in concl and "\n" not in concl and "2026" not in concl and "." not in concl.split("(")[1].split(")")[0].replace("candidate ceiling=1", ""), concl
    # a candidate from a file
    f = Path(home) / "tight.json"; f.write_text(json.dumps({"ceiling": 2}), encoding="utf-8")
    rc, out2 = GR.run(["--days", "2", "--rule", str(f)], now=now, runs=runs, home=home)
    assert rc == 0 and "vs tight" in out2, out2
    # bad flags: exit 2, nothing written
    rc3, out3 = GR.run(["--bogus"], now=now, runs=runs, home=home); assert rc3 == 2 and "usage" in out3
    # the same rule twice: identical columns
    rc4, out4 = GR.run(["--days", "2", "--set", "ceiling=%d" % runner.GOV["ceiling"]], now=now, runs=runs, home=home)
    c4 = [l for l in out4.splitlines() if l[:2] == "20" and l[4] == "-"][0].split()
    assert c4[4] == c4[5] and c4[7] == c4[8], c4

# the live state is untouched: the history file, the governor settings, no governor.json / override.json / log written
assert hashlib.sha256(hist_file.read_bytes()).hexdigest() == before
assert dict(runner.GOV) == gov_cfg_before
assert sorted(p.name for p in runs.iterdir()) == ["usage_hist.jsonl"], sorted(p.name for p in runs.iterdir())
# empty history: a plain line, no crash
rc5, out5 = GR.run(["--days", "1"], now=now, runs=Path(tempfile.mkdtemp()), home=tempfile.mkdtemp())
assert rc5 == 0 and "no usable samples" in out5, out5
print("test_governor_replay OK")
