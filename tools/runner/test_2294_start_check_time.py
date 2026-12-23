"""#2294: slow GitHub reads must not leave a lane empty while ready work waits: the start checks of one runner pass have a time limit; what was cleared in time starts,
and a cache-fresh issue starts without the read. Run: python3 tools/runner/test_2294_start_check_time.py"""
import os, sys, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, runner_spent as SP; R.FACTORY_MAX = 100
LOG = []; R.log_line = LOG.append
def mk(n): return {"number": n, "labels": ["ready-for-agent", "pack"], "title": f"t{n}", "body": "## Acceptance\n1. x", "createdAt": "2026-12-12T00:00:00Z", "updatedAt": "2026-12-12T00:00:00Z"}
clock = [0.0]; SP._clock = lambda: clock[0]
asked = []
def slow(refused):      # every check costs 60 s (a slow GitHub); `refused` = the issues whose PR waits
    def f(n): asked.append(n); clock[0] += 60; return n in refused
    return f
def run(nums, lanes, refuse, **kw):
    asked.clear(); LOG.clear(); R.REFUSED.clear(); R.SKIPPED.clear(); clock[0] = 1000.0
    picks = R.pass_choice([mk(n) for n in nums], 0, lanes, {"lanes": lanes, "stop": False, "pace_far": False}, 0, lambda n: False, refuse=R.refuse_safe("start-checks", refuse, **kw), off=lambda n: False)
    return [c["number"] for c, _ in picks]

# 20 ready issues, 4 lanes, all but #1 refused: without a limit the pass asks all 20 (20 min) before #1 starts
got = run(range(1, 21), 4, slow(set(range(2, 21))))
assert got == [1], got
assert len(asked) == 3 and clock[0] - 1000 == 180, (asked, clock[0])      # 150 s: the third check began in time, no fourth
assert R.REFUSED[20] == "budget-spent" and "budget spent" in R._refuse_why(mk(20), lambda n: False, lambda n: True, {}), R.REFUSED      # not checked is named as such, never 'PR waits'
line = [m for m in LOG if "start-checks" in m and "time limit" in m]
assert len(line) == 1 and "150 s" in line[0] and not [m for m in LOG if "GitHub read refused" in m], LOG      # one line, and it does not blame GitHub's refusal

# time is up: an issue the gh cache proves fresh still takes the free lane; a read-free local check still refuses
got = run(range(1, 21), 4, slow(set(range(1, 21))), fresh=lambda n: n >= 10, local=lambda n: "start-gate" if n == 10 else "")
assert len(got) == 4 and min(got) == 11 and R.REFUSED[10] == "start-gate", (got, R.REFUSED)

# fast checks: nothing changes, every issue is asked
def fast(n): asked.append(n); clock[0] += 1; return n != 20
assert run(range(1, 21), 4, fast) == [20] and len(asked) == 20 and not R.SKIPPED

# the resume look-ups of the blocked issues stand between the picks and their start: the same limit; not looked up = stays blocked, as a refused read
R.SKIPPED.clear(); LOG.clear(); clock[0] = 0.0; seen = []
def look(n): seen.append(n); clock[0] += 60; return {"pr": n}
f = R.timed_lookup("resume", look)
assert [f(n) for n in range(1, 7)] == [{"pr": 1}, {"pr": 2}, {"pr": 3}, None, None, None] and seen == [1, 2, 3]
assert len([m for m in LOG if "time limit" in m]) == 1
# run_pass really uses it
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "runner.py"), encoding="utf-8").read()
assert "auto_resume(issues, timed_lookup('resume', resume_lookup_safe)" in src
print("ok #2294")
