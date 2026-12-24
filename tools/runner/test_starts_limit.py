# #1662: waiting runs do not use up the starts limit. Run: python3 tools/runner/test_starts_limit.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-starts-"); os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys, json, inspect; sys.argv.append("--dry-run")
import repos; repos.GAME = ""
import runner as r, starts
r.remote._sleep = lambda s: None   # #5547: no real retry waits in the test (they made the CI job slow)

RUNS = r.RUNS
LIM = 10
alarms = []
starts.ON_LIMIT = lambda n, c, what: alarms.append((n, c, what))
take = lambda n, what="remote-%d": starts.take(n, what % n if "%d" in what else what, runs=RUNS, lim=LIM)
count = lambda n: starts.count(n, RUNS)

# --- refund: a waiting restart gives its start back; never above, never for a parked issue
take(1); take(1); assert count(1) == 2
assert starts.refund(1, 1, RUNS) == 1 and count(1) == 1
assert starts.refund(1, 5, RUNS) == 0 and count(1) == 1, "never raises the count"
assert starts.refund(0, 0) == 0, "not an issue"

# --- acceptance 1+5: an open PR waits for the owner's merge OK; every pass starts a run that only waits (resume, no fix) -> 10+ cycles, count flat, no alarm
for _ in range(25):
    base = count(2)
    take(2)                                    # the resume run's tester/review start (what launch() counts)
    assert r.settle_waiting(2, base, resumed=True, fixed=False, why="merge-OK") == 1
assert count(2) == 0 and not alarms, (count(2), alarms)     # acceptance 5: waiting restarts alone never raise the alarm

# --- same, an unreadable gate (retry) and a PURPLE park settle the same way
for why in ("retry", "parked"):
    b = count(3); take(3); r.settle_waiting(3, b, True, False, why)
assert count(3) == 0

# --- acceptance 3: a real crash (no settle) counts one; a fix round counts; a fresh worker run counts; the 10th such start parks as today
b = count(4); take(4); assert count(4) == 1                                  # crash: the run died, settle_waiting never called
b = count(5); take(5); r.settle_waiting(5, b, resumed=True, fixed=True)       # resume run that did a fix round and then waited: real work
assert count(5) == 1
b = count(6); take(6); r.settle_waiting(6, b, resumed=False, fixed=False)     # a fresh worker start that ended parked on a QUESTION
assert count(6) == 1
for i in range(LIM): take(7)
assert count(7) == LIM and not alarms
try: take(7); raise AssertionError("11th start must be refused")
except starts.LimitHit: pass
assert starts.hit(7, RUNS) and alarms == [(7, LIM, "remote-7")], alarms         # parked, ONE alarm, as before
assert r.settle_waiting(7, 0, True, False) == 0 and count(7) == LIM            # a parked issue is never refunded

# --- acceptance 1+2: the pass. An open PR held for the owner's merge OK: 10 passes start no run and add no start
n = 8
(RUNS / str(n)).mkdir(parents=True, exist_ok=True)
r._resume_file(n, "merge_ok_hold").write_text(json.dumps({"pr": 80, "sha": "abc", "issues": [n]}), encoding="utf-8")
posted = []
r.MERGE_OK_POST = lambda *a, **k: posted.append(a)
info = {"pr": 80, "sha": "abc", "mergeable": "MERGEABLE", "verdict": "VERDICT: PASS"}
for tick in range(10):
    ch = r.open_pr_resumes([{"number": n}], lambda k: info, gate=lambda *a: "closed")
    assert ch == [], f"tick {tick}: no run for an issue that only waits for the owner's OK"
    assert r.held_refuse(gate=lambda *a: "closed", lookup=lambda k: info)(n), "takes no lane slot either"
assert count(n) == 0
ch = r.open_pr_resumes([{"number": n}], lambda k: info, gate=lambda *a: "open")  # the owner tapped: it goes on
assert ch and not r._resume_file(n, "merge_ok_hold").exists()

# --- acceptance 4: closed issue: no run in a pass; an OPEN issue with an older merged lane/<n> PR (reopened, the canary #653) still runs
chosen = [{"number": 1577}, {"number": 1576}, {"number": 1586}, {"number": 653}, {"number": 1600}, {"number": 1601}]
state = {1577: "CLOSED", 1576: "OPEN", 1586: "CLOSED", 653: "OPEN", 1600: "OPEN", 1601: ""}
kept = r.drop_over(chosen, state=lambda k: state[k])
assert [c["number"] for c in kept] == [1576, 653, 1600, 1601], kept   # reopened issues with merged PRs kept; unreadable ('') never blocks
assert "merged" not in inspect.signature(r.drop_over).parameters, "an old merged PR must never drop an open issue"
def boom(k): raise OSError("gh down")
assert [c["number"] for c in r.drop_over([{"number": 5}], state=boom)] == [5], "an error never drops an issue"
assert "start_checks(cs" in inspect.getsource(r.run_pass) and "drop_over(cs)" in inspect.getsource(r.start_checks)      # #5402: the start checks moved to runner_fill.py

# --- the handlers in process_locked really settle (waiting exits) and a real fix round is marked
src = inspect.getsource(r.process_locked)
for why in ("parked", "merge-OK", "retry"): assert f'"{why}")' in src, why
assert "fixed[0] = True" in src and "resumed[0] = bool(step)" in src
print("ok #1662 waiting runs do not use up the starts limit; closed issues get no run, reopened ones still run")
