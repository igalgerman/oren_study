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
# 3a. PC idle (1 local lane) + 2 cloud allowed: allowed 2 and 2 running = no third start (main started a 3rd on the local lane: cap was allowed + local)
picks = R.pass_choice(issues, 1, 2, GV, 0, lambda n: False, off=lambda n: False)
assert picks == [], f"third start on the local lane with 2 allowed and 2 running: {picks}"
# 3b. the 11 Dec leak: the two running cloud runs have NO `where` record in this runner's .runs (PC off gap, runs started elsewhere): where_of says "local", the PC is busy
# (local lanes 0), so the cloud slots looked free and a third issue started. Running holders beyond the local lanes count against the cloud slots.
R.RUNS = Path(tempfile.mkdtemp(prefix="runs-nowhere-"))
assert R.where_of(1) == "local"
picks = R.pass_choice(issues, 0, 2, GV, 0, lambda n: False, off=lambda n: False)
assert picks == [], f"third start with 2 allowed and 2 running (no where record): {picks}"
# a live fix round (no in-progress label) holds a lane too; a worker whose RESULT is out holds none
picks = R.pass_choice([it(1, "in-progress"), it(3), it(4)], 0, 2, GV, 0, lambda n: False, off=lambda n: False, fx={5}, fin=lambda n: False)
assert len(picks) <= 1
# 4. startup.py state reads the same count
import startup
assert startup.lane_numbers(issues, runs, now) == L.counted(issues, runs, now)
print("ok: test_3422_one_count")
