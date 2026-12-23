"""#4139: an off-lane local run (finished worker, waiting on a merge) holds no local lane: with 1 local lane it does not stop a ready issue from starting.
Run: python3 tools/runner/test_4139_off_lane_local.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import runner as R; R.FACTORY_MAX = 100

def it(n, *labels): return {"number": n, "labels": list(labels), "title": f"t{n}", "createdAt": f"2026-12-11T0{n % 10}:00:00Z", "body": "## Acceptance\n- [ ] x\n"}
issues = [it(1, "ready-for-agent"), it(9, "in-progress")]
# the repro of the review finding: 1 local lane, #9 runs locally but is off-lane
picks = R.pass_choice(issues, 1, 0, {"lanes": 1, "stop": False}, 0, lambda n: False, where=lambda n: "local", off=lambda n: n == 9)
assert [(c["number"], w) for c, w in picks] == [(1, "local")], (picks, R.PICK_WHY)
# the other half: an ON-lane local run still holds the one local lane: nothing starts, and the reason is named (never empty)
picks = R.pass_choice(issues, 1, 0, {"lanes": 1, "stop": False}, 0, lambda n: False, where=lambda n: "local", off=lambda n: False)
assert picks == [] and R.PICK_WHY, (picks, R.PICK_WHY)
# with a cloud lane too, the off-lane local run leaves the local lane free: the ready issue starts locally, not in the cloud
picks = R.pass_choice(issues, 1, 1, {"lanes": 2, "stop": False}, 0, lambda n: False, where=lambda n: "local", off=lambda n: n == 9)
assert [(c["number"], w) for c, w in picks] == [(1, "local")], picks
print("ok #4139: an off-lane local run holds no local lane; an on-lane one still does")
