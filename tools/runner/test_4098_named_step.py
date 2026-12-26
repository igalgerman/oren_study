"""#4098: a pass with 0 working, 1 lane allowed and a ready issue either starts it or names the ONE step that emptied the picks, never 'picked nothing' / 'unexplained'.
Run: python3 tools/runner/test_4098_named_step.py"""
import os, tempfile, json, time; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import runner as R, reason, dot_snapshot; R.FACTORY_MAX = 100   # #3766: not about the factory cap

def it(n, *labels): return {"number": n, "labels": ["ready-for-agent", *labels], "title": f"t{n}", "createdAt": f"2026-12-11T0{n}:00:00Z", "body": "## Acceptance\n- [ ] x\n"}
issues = [it(1), it(2)]
def run(gv, **kw):
    picks = R.pass_choice(issues, 0, 1, gv, 0, lambda n: False, off=lambda n: False, **kw)
    return picks, (R.PICK_WHY[0] if R.PICK_WHY else "")
GV = {"lanes": 1, "stop": False}
# a free lane and a ready issue: it starts
picks, why = run(GV)
assert len(picks) == 1 and why == "", (picks, why)
# every pick refused by the start checks: the step names the refused issues
picks, why = run(GV, refuse=lambda n: True)
assert picks == [] and why.startswith("start checks:") and "#1" in why, why
# the governor stop / week used empties the picks after select
picks, why = run({**GV, "week_pct": 100})
assert picks == [] and why.startswith("stop_filter:"), why
# the full path to the saved reason and the alarm: NO-START names the step, never 'picked nothing' or 'unexplained'
r = reason.classify({"why": "auto lanes", "stop": False, "lanes": 1}, 2, {}, [], "", "", "", False, False, busy=0, picked=[], dropped={}, results=[], step=why)
assert r["code"] == "NO-START" and why in r["text"] and "picked nothing" not in r["text"] and "unexplained" not in r["text"], r
runs = os.environ["RUNNER_RUNS"]
dot_snapshot.write_pass(runs, 2, 0, r["text"], code=r["code"], issues=[], picked=[], step=why)
a = reason.alarm_why(runs)
assert "NO-START" in a and "stop_filter:" in a, a
import lane_count as L
assert "stop_filter:" in L.factor({"why": "auto lanes"}, 2, True, "", a), "the lane line carries the step"
# the pass's lane count: a finished or waiting run holds no lane, a live fix round does (#3574: lane_count.holders, the one count)
_i = [{"number": n, "labels": ["in-progress"]} for n in (4, 5, 6)]
assert L.holders(_i, runs, 0, off=lambda n: n in (4, 6), fin=lambda n: False, fx={6}) == [5, 6] and L.holders(_i, runs, 0, fin=lambda n: n == 5) == [4, 6]
print("ok #4098 named step")
