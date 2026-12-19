"""#3655: the pass gate counts hand-started runs (manual + in-progress) and never counts a parked one (blocked + manual).
Run: python3 tools/runner/test_3655_gate_counts.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import runner as R, lane_count as L; R.FACTORY_MAX = 100

def it(n, *labels): return {"number": n, "labels": list(labels), "title": f"t{n}", "createdAt": f"2026-12-10T0{n}:00:00Z", "body": "## Acceptance\n- [ ] x\n"}
GV = {"lanes": 1, "stop": False}
def pick(issues): return [c["number"] for c, _ in R.pass_choice(issues, 0, 1, GV, 0, lambda n: False, off=lambda n: False)]
ready = it(5, "ready-for-agent")
# a hand run holds the one allowed lane: nothing new starts (failed before: the gate ignored manual runs, 12 Dec 05:47)
assert pick([it(3, "manual", "in-progress"), ready]) == [], "a hand run was not counted by the gate"
# a parked issue (blocked + manual + in-progress left over) is not running: the lane is free
assert L.hand_started([it(3, "manual", "in-progress", "blocked")]) == [], "a parked issue counted as running"
assert pick([it(3, "manual", "in-progress", "blocked"), ready]) == [5], "a parked issue held a lane"
# a cloud run (in-progress, no manual) still counts, as before; nothing running -> starts
assert pick([it(3, "in-progress"), ready]) == []
assert pick([ready]) == [5]
print("ok: test_3655_gate_counts")
