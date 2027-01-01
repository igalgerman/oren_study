"""#6823: a fix round that has waited 20 minutes for a lane goes before every new start but a show stopper (P0, main-red, showstopper).
Fake clock, no sleeping, no GitHub. Run: python3 tools/runner/test_6823_fix_wait.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import lane_count as L

T = 1_800_000_000.0
new = lambda n, *labels: {"number": n, "labels": ["ready-for-agent", "game", *labels], "createdAt": "2026-12-18T00:00:00Z", "body": "x\n## Acceptance\n- [ ] a"}
nums = lambda picks: [c["number"] for c in picks]

# ---- 1. the waited time counts from the first poll of the wait ----
d = Path(tempfile.mkdtemp(prefix="runs-6823-"))
L.write_working(d, T, [77], 0, 1)                      # the one lane is taken, and stays taken
clk = [T]; seen = []
def tick(s):
    seen.append(L.fix_waited(d, clk[0]).get(5))
    clk[0] += s; L.write_working(d, clk[0], [] if len(seen) >= 25 else [77], 0, 1)
assert L.wait_for_fix_lane(d, 5, ["P2"], {"lanes": 1}, lambda: clk[0], tick, poll_s=60, log=lambda m: None) is True
assert seen[0] == 0 and seen[20] == 1200 and seen[24] == 1440, seen       # later polls do not reset it
assert L.fix_waited(d, clk[0]) == {}
# a dead waiter's old marker holds nothing, and a new wait of the same issue counts from its own first poll
L.mark_fix_wait(d, 9, [], T)
assert L.fix_waited(d, T + 3600) == {} and L.fix_waiters(d, T + 3600) == {}
L.mark_fix_wait(d, 9, [], T + 3600); assert L.fix_waited(d, T + 3600) == {9: 0}
L.clear_fix_wait(d, 9)
print("ok #6823 waited time")

# ---- 2. the pure rule ----
long, short = {5: 1200}, {5: 1199}
for label in ("P1", "owner-order", "owner-now", "express"):
    keep, lines = L.fix_first([new(10, label)], {5: ["P2"]}, 1, long)
    assert keep == [] and "#5" in lines[0] and "waited 20 min" in lines[0], (label, keep, lines)
    assert nums(L.fix_first([new(10, label)], {5: ["P2"]}, 1, short)[0]) == [10], label     # under 20 min: the #4694 rule
assert L.fix_first([new(10, "P2")], {5: ["P3"]}, 1, long)[0] == []                          # a higher priority waits too
for label in ("P0", "main-red", "showstopper"):
    keep, lines = L.fix_first([new(11, label)], {5: ["P2"]}, 1, long)
    assert nums(keep) == [11] and label in lines[0] and "waited 20 min" in lines[0], (label, keep, lines)
# two waiting rounds, one free lane: nothing new; one waiting round, two free lanes: the second lane goes to a new start
assert L.fix_first([new(12, "P1"), new(13, "P1")], {5: [], 6: []}, 1, {5: 1300, 6: 1300})[0] == []
assert nums(L.fix_first([new(12, "P1"), new(13, "P1")], {5: []}, 2, long)[0]) == [12]
# a fast-path start counts against the lane only against a round that waited 20 min
fast = new(14, "fast-path")
assert L.fix_first([fast], {5: []}, 1, long, fast={14})[0] == []
assert nums(L.fix_first([fast], {5: []}, 1, short, fast={14})[0]) == [14]
assert nums(L.fix_first([fast, new(15)], {5: []}, 2, long, fast={14})[0]) == [14]           # it took one of the two: the other stays for the fix
# mixed waits: the round under 20 min does not hold what the #4694 rule lets go first; the long one keeps its one lane
for label in ("owner-order", "owner-now", "express", "fast-path"):
    quick = {16} if label == "fast-path" else set()
    assert nums(L.fix_first([new(16, label)], {5: ["P2"], 6: ["P2"]}, 2, {5: 1300, 6: 60}, fast=quick)[0]) == [16], label
print("ok #6823 fix_first rule")

# ---- 3. pass_choice (the runner's own path) ----
import runner as R
R.RUNS = d; R.FAST_LANES = 1; R.EXPRESS = 0
for f in (d / "fixwait").glob("*.json"): f.unlink()
now = [T + 10_000]; real_time = R.time.time; R.time.time = lambda: now[0]
def wait(n, minutes):            # polls every 60 s for `minutes`, the last one now
    for k in range(minutes, -1, -1): L.mark_fix_wait(d, n, ["P2"], now[0] - 60 * k)
logged = []; saved = R.log_line; R.log_line = logged.append
def pick(issues, lanes=1, **gv):
    return [c["number"] for c, _ in R.pass_choice(issues, 0, 4, {"lanes": lanes, "stop": False, **gv}, 0, lambda n: False, where=lambda n: "remote", off=lambda n: False, fx=(), fin=None)]
try:
    wait(5, 22)
    for label in ("P1", "owner-order", "owner-now", "express", "fast-path"):
        issue = new(20, label)
        if label in ("fast-path", "owner-now"): issue["labels"].remove("game")         # a real fast-path start (fast_ok)
        assert pick([issue]) == [], (label, logged)
    assert pick([new(21, "P0")]) == [21] and pick([new(22, "main-red")]) == [22] and pick([new(23, "showstopper")]) == [23]
    # one decision line, naming the waiting issue and its waited minutes, not again on the next pass
    R.log_fix_first([]); logged.clear()
    assert pick([new(24, "P1")]) == []
    now[0] += 60; L.mark_fix_wait(d, 5, ["P2"], now[0])
    assert pick([new(24, "P1")]) == []
    said = [l for l in logged if "#5" in l]
    assert len(said) == 1 and "#24" in said[0] and "waited 22 min" in said[0], logged
    # two waiting rounds, one free lane; then one round and two free lanes
    wait(6, 21)
    assert pick([new(25, "P1")]) == []
    L.clear_fix_wait(d, 6)
    assert pick([new(25, "P1"), new(26, "P1")], lanes=2) == [25]            # the lane limit is not raised: one of the two lanes is kept
    # one lane, busy with a running task: nothing starts beside it (the limit is as before)
    assert pick([{"number": 30, "labels": ["in-progress"], "createdAt": "2026-12-18T00:00:00Z", "body": ""}, new(27, "P1")]) == []
    # no normal lane allowed (governor stop, budget 0): the fix round may not go either, so it holds no start that may
    wait(5, 22)
    def fast_start(n, label): issue = new(n, label); issue["labels"].remove("game"); return issue
    stop, zero = {"stop": True, "lane_changed_at": 1}, {"budget_zero": True, "lane_changed_at": 1}
    for label, gv in (("owner-now", stop), ("fast-path", stop), ("owner-now", zero)):
        assert L.allowed_of({"lanes": 0, **gv}) == 0
        assert pick([fast_start(28, label)], lanes=0, **gv) == [28], (label, gv, R.PICK_WHY)
        assert pick([fast_start(28, label)]) == [], label                  # the same start with a normal lane allowed: held
finally: R.log_line = saved; R.time.time = real_time
print("ok #6823 pass_choice")
