"""#3894: (1) a CI-red fix round of a run past review PASS waits for a lane like a review fix round (wait_fix_lane, then it holds the lane: clear_pass),
and gives the lane back after the round (past PASS again); a run that still holds its lane does not wait. (2) a run started in the last few minutes that the
lane count (working.json) does not list yet is seen by the fix-lane wait. Fake clock, no sleeping. Run: python3 tools/runner/test_3894_ci_fix_lane.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json
from pathlib import Path
import runner as R
import lane_count as L

T = 1_800_000_000.0
RUNS = Path(tempfile.mkdtemp(prefix="runs-3894-"))
R.RUNS = RUNS

# ---- 1. the CI-red round waits for a lane, holds it while it runs, frees it after ----
waits = []
saved = R.wait_fix_lane
try:
    R.wait_fix_lane = lambda n, labels, log=None, ended=None: (waits.append((n, list(labels))), True)[1]
    R.mark_pass(41, kick=lambda: None)                           # the run sat past review PASS (CI wait): it holds no lane
    seen = []
    assert R.ci_fix_round(41, ["ready-for-agent"], lambda: (seen.append(R.off_lane(41)), True)[1]) is True
    assert waits == [(41, ["ready-for-agent"])], waits           # it asked for a lane first, like a review fix round
    assert seen == [False], seen                                 # while the resolver runs, the run holds its lane (counted)
    assert R._pass_file(41).exists()                             # after the round: past PASS again, the lane is free for the next start
    # a run that still holds its lane (no PASS yet) does not wait for a second one
    waits.clear(); R.clear_pass(42)
    assert R.ci_fix_round(42, [], lambda: True) is True and waits == [] and not R._pass_file(42).exists()
    # no lane while the run ended: no resolver run
    R.wait_fix_lane = lambda n, labels, log=None, ended=None: False
    R.mark_pass(43, kick=lambda: None); ran = []
    try: R.ci_fix_round(43, [], lambda: ran.append(1) or True); raise AssertionError("no Ended")
    except R.Ended: pass
    assert ran == [] and R._pass_file(43).exists()
    # the resolver fails: the run is still past PASS after it (the lane is not kept)
    R.wait_fix_lane = lambda n, labels, log=None, ended=None: True
    R.mark_pass(44, kick=lambda: None)
    try: R.ci_fix_round(44, [], lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    except RuntimeError: pass
    assert R._pass_file(44).exists()
finally: R.wait_fix_lane = saved
print("ok #3894 CI-red round waits for a lane")

# ---- 2. a start in the last few minutes counts in the fix-lane wait even before the lane count lists it ----
d = Path(tempfile.mkdtemp(prefix="runs-3894b-"))
L.write_working(d, T, [], 0, 0)                                  # the count minute: nothing working
(d / "stats.jsonl").write_text(json.dumps({"ts": T + 30, "issue": 77, "event": "start"}) + "\n", encoding="utf-8")   # a run started after it
ok, why = L.fix_room(d, 5, T + 60, [], {"lanes": 1}, own=False, stale_ok=False)
assert not ok and "working 1" in why, why                        # the one lane is taken by #77: the fix round waits
assert L.fix_room(d, 5, T + 60, [], {"lanes": 2}, own=False)[0]  # room for both
ok77, _ = L.fix_room(d, 77, T + 60, [], {"lanes": 1}, own=False); assert ok77, "a run's own start does not block its own fix round"
L.write_working(d, T + 90, [77], 0, 1)                           # the count caught up: no double count
assert L.fix_room(d, 5, T + 100, [], {"lanes": 2}, own=False)[0]
(d / "stats.jsonl").write_text(json.dumps({"ts": T - 1000, "issue": 78, "event": "start"}) + "\n", encoding="utf-8")   # an old start: not recent
L.write_working(d, T, [], 0, 0)
assert L.fix_room(d, 5, T + 60, [], {"lanes": 1}, own=False)[0]
# the wait itself: a start right before it is seen, the fix waits until the count shows the lane free
L.write_working(d, T, [], 0, 0)
(d / "stats.jsonl").write_text(json.dumps({"ts": T + 5, "issue": 79, "event": "start"}) + "\n", encoding="utf-8")
clk = [T + 10]; sl = []
def tick(s): sl.append(s); clk[0] += s; L.write_working(d, clk[0], [] if len(sl) >= 2 else [79], 0, 0)
assert L.wait_for_fix_lane(d, 5, [], {"lanes": 1}, lambda: clk[0], tick, poll_s=60, max_wait_s=3600, log=lambda m: None) is True
assert len(sl) == 2, sl                                          # it waited while #79 held the lane, went once it was free
print("ok #3894 recent start seen by the lane wait")
