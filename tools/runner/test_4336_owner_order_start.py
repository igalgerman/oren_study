"""#4336: a ready owner-order issue is started by the pass when a lane is free (also when express / P0 / older issues are ready), and a pass
that picks nothing for ready issues says why (PICK_WHY) so the failed-pass alarm names the step.
Run: python3 tools/runner/test_4336_owner_order_start.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import runner as R

def it(n, *labels, day=10):
    return {"number": n, "labels": ["ready-for-agent", "pack", *labels], "title": f"t{n}", "createdAt": f"2026-12-{day:02d}T0{n % 10}:00:00Z", "body": "## Acceptance\n- [ ] x\n"}
GV = {"lanes": 3, "stop": False}
def pick(issues, local=0, remote=3, gv=GV, busy_off=lambda n: False):
    return [c["number"] for c, _ in R.pass_choice(issues, local, remote, gv, 0, lambda n: False, off=busy_off)]

# 1. three ready owner orders, three free lanes: all start (the 15 Dec case: 4329-4331)
assert sorted(pick([it(4329, "owner-order"), it(4330, "owner-order"), it(4331, "owner-order")])) == [4329, 4330, 4331]
# 2. an owner order starts first, ahead of express and older issues, with one free lane (#5720: only a show stopper, P0, goes first)
q = [it(1, day=1), it(2, "express"), it(4, "owner-order", day=15)]
assert pick(q, remote=1, gv={"lanes": 1, "stop": False}) == [4, 2], pick(q, remote=1, gv={"lanes": 1, "stop": False})      # #6440: the express one has its own lane, after the owner order
assert pick(q + [it(3, "P0")], remote=1, gv={"lanes": 1, "stop": False}) == [3, 2], "the show stopper first; the express one in its own lane (#6440)"
# 3. the owner order also starts when the governor says stop? only the express rule applies: owner-order is no express, so it is held (documented)
# 4. one lane busy of two: the free lane goes to the owner order
busy = it(7, "in-progress")
assert pick([busy, it(1, day=1), it(4, "owner-order", day=15)], remote=2, gv={"lanes": 2, "stop": False}) == [4]
# 5. nothing picked for ready issues -> a reason is recorded (the alarm names it)
R.pass_choice([it(8, "owner-order")], 0, 0, {"lanes": 0, "stop": True}, 0, lambda n: False, off=lambda n: False)
assert R.PICK_WHY, "a pass that starts nothing for a ready owner order must say which step held it"
print("ok")

# 6. the failed-pass alarm names the pass's OWN reason (pass.json idle_cause / step), not only the launcher's exit code
import watchdog as W
last = {"key": [4329, 4330], "rc": 0, "tail": ""}
pj = {"idle_cause": "start checks: all 2 pick(s) refused", "step": "start-checks: GitHub read refused"}
r = W.pass_reason(last, pj)
assert "started nothing" in r and "start-checks: GitHub read refused" in r and "all 2 pick(s) refused" in r, r
assert W.pass_reason(last, None) == W.pass_reason(last), "no pass.json: the text is as before"
assert "exited rc 1" in W.pass_reason({"key": [1], "rc": 1, "tail": "x"}, pj) and "start-checks" in W.pass_reason({"key": [1], "rc": 1, "tail": "x"}, pj)
print("ok 6")
