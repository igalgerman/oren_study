"""#4694: a PR whose fix / resolve round waits for a lane goes before a new issue of the same or lower priority; a P1 or owner-order new issue still goes first.
The decision is one runner log line. Fake clock, no sleeping, no GitHub. Run: python3 tools/runner/test_4694_fix_first.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import lane_count as L

T = 1_800_000_000.0
new = lambda n, *labels: {"number": n, "labels": ["ready-for-agent", "game", *labels], "createdAt": "2026-12-18T00:00:00Z", "body": "x\n## Acceptance\n- [ ] a"}

# ---- 1. the pure rule: one free lane, one waiting FIX round (P2) ----
keep, lines = L.fix_first([new(10, "P2")], {5: ["P2"]}, 1)
assert keep == [] and len(lines) == 1, (keep, lines)                     # the FIX run takes the lane, the new P2 waits
assert "#5" in lines[0] and "#10" in lines[0] and "fix" in lines[0].lower(), lines
keep, _ = L.fix_first([new(11, "P3")], {5: ["P2"]}, 1); assert keep == []            # lower priority waits too
keep, _ = L.fix_first([new(12)], {5: []}, 1); assert keep == []                       # no P label = P2 on both sides
keep, lines = L.fix_first([new(13, "P1")], {5: ["P2"]}, 1)
assert [c["number"] for c in keep] == [13] and len(lines) == 1 and "#13" in lines[0] and "P1" in lines[0], lines   # P1 goes first, said in one line
keep, lines = L.fix_first([new(14, "owner-order")], {5: ["P2"]}, 1)
assert [c["number"] for c in keep] == [14] and "owner-order" in lines[0], lines        # the owner's order goes first
keep, _ = L.fix_first([new(15, "P0")], {5: ["P2"]}, 1); assert [c["number"] for c in keep] == [15]
keep, _ = L.fix_first([new(16, "P2")], {5: ["P3"]}, 1); assert [c["number"] for c in keep] == [16]    # a higher-priority new issue beats a lower FIX round
keep, lines = L.fix_first([new(17, "P2")], {}, 1); assert [c["number"] for c in keep] == [17] and lines == []   # nothing waits: no change, no line
keep, _ = L.fix_first([new(18, "P2"), new(19, "P2")], {5: ["P2"]}, 2); assert [c["number"] for c in keep] == [18]   # two lanes: one for the fix, one for the first new issue
keep, _ = L.fix_first([new(20, "P2")], {5: ["P2"], 6: ["P2"]}, 3); assert [c["number"] for c in keep] == [20]
print("ok #4694 fix_first rule")

# ---- 2. the waiter markers: wait_for_fix_lane writes one while it waits and removes it when it goes ----
d = Path(tempfile.mkdtemp(prefix="runs-4694-"))
L.write_working(d, T, [77], 0, 1)                                        # the one lane is taken
clk = [T]; seen = []
def tick(s):
    seen.append(dict(L.fix_waiters(d, clk[0])))
    clk[0] += s; L.write_working(d, clk[0], [], 0, 0)                    # the lane frees
assert L.wait_for_fix_lane(d, 5, ["P2"], {"lanes": 1}, lambda: clk[0], tick, poll_s=60, log=lambda m: None) is True
assert seen == [{5: ["P2"]}], seen                                       # while it waited, the pass could see it
assert L.fix_waiters(d, clk[0]) == {}                                    # it went: no marker left
# an old marker (a dead waiter) is no waiter
L.mark_fix_wait(d, 9, ["P2"], T); assert 9 in L.fix_waiters(d, T + 60) and 9 not in L.fix_waiters(d, T + 3 * 3600)
# the run ended while waiting: the marker is gone too
L.write_working(d, T, [77], 0, 1)
assert L.wait_for_fix_lane(d, 8, [], {"lanes": 1}, lambda: T + 1, lambda s: None, log=lambda m: None, ended=lambda: True) is False
assert 8 not in L.fix_waiters(d, T + 1)
print("ok #4694 waiter markers")

# ---- 3. pass_choice: a waiting fix round holds the free lane against a new P2, not against a P1 ----
import runner as R
R.RUNS = d
for f in (d / "fixwait").glob("*.json"): f.unlink()
L.mark_fix_wait(d, 5, ["P2"], R.time.time())
logged = []; saved = R.log_line
R.log_line = logged.append
try:
    gv = {"lanes": 1, "stop": False}
    pick = lambda issues: [c["number"] for c, _ in R.pass_choice(issues, 0, 1, gv, 0, lambda n: False, where=lambda n: "remote", off=lambda n: False, fx=(), fin=None)]
    assert pick([new(10, "P2")]) == [], (logged, R.PICK_WHY)                          # one free lane, one FIX round, one new P2 -> the FIX round gets it
    assert any("#5" in l and "#10" in l for l in logged), logged         # one runner log line: which run, why
    logged.clear()
    assert pick([new(13, "P1")]) == [13]                                 # a new P1 starts
    assert any("#13" in l and "P1" in l for l in logged), logged
    for f in (d / "fixwait").glob("*.json"): f.unlink()
    assert pick([new(10, "P2")]) == [10]                                 # no fix round waits: the new issue starts as before
finally: R.log_line = saved
print("ok #4694 pass_choice gives the lane to the waiting fix round")
