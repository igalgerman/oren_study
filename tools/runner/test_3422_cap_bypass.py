"""#3422: the governor lane cap also holds the bypass starts (tester wait, fast path) of a pass; only P0 / main-red / owner-now go past a full cap (the canary keeps its own slot, #910).
Run: python3 tools/runner/test_3422_cap_bypass.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import runner as R; R.FACTORY_MAX = 100   # #3766: this test is not about the factory cap

def it(n, *labels): return {"number": n, "labels": ["ready-for-agent", *labels], "title": f"t{n}", "createdAt": f"2026-12-10T0{n}:00:00Z", "body": "## Acceptance\n- [ ] x\n"}
GV = {"lanes": 1, "stop": False}
def pick(issues, local=0, remote=1, tester=None):
    return [c["number"] for c, _ in R.pass_choice(issues, local, remote, GV, 0, lambda n: False, tester=tester, off=lambda n: False)]

# one lane, held by #1 (in progress): at the cap
busy = it(1, "in-progress")
# 1. a tester wait does not start past the full cap; a P0 one does
assert pick([busy, it(2)], tester=lambda n: n == 2) == [], "tester wait bypassed the cap"
assert pick([busy, it(3, "P0")], tester=lambda n: n == 3) == [3]
# 2. a fast-path task does not start past the full cap (the old fast slot did)
assert pick([busy, it(4, "fast-path", "tooling")]) == [], "fast path bypassed the cap"
# 3. below the cap everything still starts (floor: 1 lane, nothing busy)
assert pick([it(2)], tester=lambda n: n == 2) == [2]
assert pick([it(4, "fast-path", "tooling")]) == [4]
# 4. main-red goes past a full cap
assert pick([busy, it(5, "main-red", "fast-path", "tooling")]) == [5]
assert pick([busy, it(6, "owner-now", "tooling")]) == [6]   # the owner asked for it
# 5. a run past PASS (off lane) holds no lane: its tester merge starts, and the normal worker takes the lane the off-lane run left free
off1 = lambda n: n == 1
def pick_off(issues, tester): return [c["number"] for c, _ in R.pass_choice(issues, 0, 1, GV, 0, lambda n: False, tester=tester, off=off1)]
assert pick_off([busy, it(2)], lambda n: n == 2) == [2], "tester merge held by an off-lane run"
assert sorted(pick_off([busy, it(2), it(3)], lambda n: n == 2)) == [2, 3], "the tester merge and the normal worker (the free lane) both start"
print("ok: test_3422_cap_bypass")
