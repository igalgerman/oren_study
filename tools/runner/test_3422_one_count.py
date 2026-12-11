"""#3422: ONE working count for the runner's start gate, startup.py state and the watchdog alarms (lane_count.counted), and no third start with 2 allowed and 2 cloud runs live.
Run: python3 tools/runner/test_3422_one_count.py"""
import os, tempfile, time; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import runner as R, lane_count as L

def it(n, *labels): return {"number": n, "labels": ["ready-for-agent", *labels], "title": f"t{n}", "createdAt": f"2026-12-11T0{n}:00:00Z", "body": "## Acceptance\n- [ ] x\n"}
runs = Path(tempfile.mkdtemp(prefix="runs-count-")); now = time.time()
# 1. two cloud runs live (in-progress, `where` = remote), one open fix round on #3 (no label): counted the same by every caller
issues = [it(1, "in-progress"), it(2, "in-progress"), it(3), it(4)]
for n in (1, 2): (runs / str(n)).mkdir(); (runs / str(n) / "where").write_text("remote")
assert L.counted(issues, runs, now) == [1, 2]
assert L.counted(issues, runs, now) == L.running(issues, runs, now), "counted is the one running()"
# 2. a leftover stage-less finished worker (RESULT line, no live pid) holds no lane, for every caller alike
(runs / "2" / "worker1.out").write_text("RESULT: DONE x\n")
assert L.counted(issues, runs, now) == [1]
(runs / "2" / "worker1.out").unlink()
# 3. 2 allowed, 2 cloud runs live: the start gate starts no third issue
GV = {"lanes": 2, "stop": False}
picks = R.pass_choice(issues, 0, 2, GV, 0, lambda n: False, off=lambda n: False)
assert picks == [], f"third start with 2 allowed and 2 running: {picks}"
# 4. startup.py state reads the same count
import startup
assert startup.lane_numbers(issues, runs, now) == L.counted(issues, runs, now)
print("ok: test_3422_one_count")
