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
assert R.REFUSED[20] == "time-limit" and "time limit" in R._refuse_why(mk(20), lambda n: False, lambda n: True, {}), R.REFUSED      # not checked is named as such, never 'PR waits'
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
# picks left unread by the time limit are checked first on the next pass (the same first ones must not use the time every pass)
def one_pass(nums, lanes, check):
    inner = R.refuse_safe("start-checks", check); inner.first = SP.load_unread(); rf = R.once(inner)      # as run_pass wraps it (#5402)
    asked.clear(); R.REFUSED.clear(); R.SKIPPED.clear(); clock[0] += 1000
    picks = R.pass_choice([mk(n) for n in nums], 0, lanes, {"lanes": lanes, "stop": False, "pace_far": False}, 0, lambda n: False, refuse=rf, off=lambda n: False)
    SP.save_unread(inner, R.REFUSED)
    return [c["number"] for c, _ in picks]
assert one_pass(range(1, 9), 4, slow(set(range(1, 8)))) == [] and asked == [1, 2, 3], asked
assert SP.load_unread() == [4, 5, 6, 7, 8], SP.load_unread()
assert one_pass(range(1, 9), 4, slow(set(range(1, 8)))) == [] and asked == [4, 5, 6], asked
assert SP.load_unread()[:2] == [7, 8], SP.load_unread()      # the longest waiting stay at the front
assert one_pass(range(1, 9), 4, slow(set(range(1, 8)))) == [8] and asked[:2] == [7, 8], asked
left = SP.load_unread()
assert one_pass(range(1, 9), 0, slow(set())) is not None and (asked or SP.load_unread() == left), (asked, left)      # a pass that checks nothing keeps the list

# a pick held for the owner's merge-OK is read live once; for 10 minutes a second pass reads nothing, while the gh cache shows the same head, no red check
import json
SHA = "a" * 40; reads = []
pr = {"number": 70, "state": "OPEN", "headRefOid": SHA, "statusCheckRollup": [{"state": "SUCCESS", "conclusion": "SUCCESS"}]}
cache = {"prs": [pr]}; R.ghcache._usable = lambda now, max_age=None: cache
R.MERGE_OK_POST = lambda *a: None
def look(n): reads.append("lookup"); return {"sha": pr["headRefOid"], "pr": 70}
def gate(p, sha, issues): reads.append("gate"); return "closed"
def hold(**kw):
    f = R._resume_file(9, "merge_ok_hold"); f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"pr": 70, "sha": SHA, "issues": [9], **kw}), encoding="utf-8")
wall = [5000.0]; SP._wall = lambda: wall[0]
def held(): reads.clear(); return R.held_refuse(gate, look)(9)
hold()
assert held() is True and reads == ["lookup", "gate"], reads
wall[0] += 599
assert held() is True and reads == [], reads
wall[0] += 2
assert held() is True and reads == ["lookup", "gate"], reads      # older than 10 minutes: read again
pr["statusCheckRollup"] = [{"state": "FAILURE", "conclusion": "FAILURE"}]
assert held() is True and reads == ["lookup", "gate"], reads      # a red check: read live
pr["statusCheckRollup"] = []; pr["headRefOid"] = "b" * 40
assert held() is False and reads[0] == "lookup", reads            # a new head: read live, the hold is dropped
pr["headRefOid"] = SHA; hold(); held(); cache = None
assert held() is True and reads == ["lookup", "gate"], reads      # no usable cache: unknown, read live
cache = {"prs": [pr]}; R.model_gate_cleared = lambda *a: False; R.APPROVER_STUCK = lambda *a: False; R.BEHIND_BY = lambda *a: 0
hold(model=True); held()
assert held() is True and "lookup" in reads, reads                # a wait for the approver (not the owner) is never cached
# run_pass really uses it
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "runner.py"), encoding="utf-8").read()
assert "auto_resume(issues, R.timed_lookup('resume', R.resume_lookup_safe)" in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "runner_house.py"), encoding="utf-8").read()
assert "_in.first = load_unread()" in src and "once(_in)" in src and "save_unread(_in, REFUSED)" in src
print("ok #2294")
