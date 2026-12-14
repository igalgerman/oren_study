"""#3949: the loop alarm names only steps of the main loop; a spent GitHub budget is not retried.
Run: python3 tools/runner/test_loop_names.py"""
import os, tempfile, threading, sys; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, runner as R

logs = []; W.log = logs.append

# 1. main-loop steps count; a step on a background / fast thread is reported apart (it does not delay the loop)
W._times.clear(); W._main_times.clear()
W.step("main_a", lambda: None)
box = {}
def other(): W.step("tail_b", lambda: None)
t = threading.Thread(target=other, name="tick-bg-tail_0"); t.start(); t.join()
t = threading.Thread(target=lambda: W.step("fast_c", lambda: None), name=W.FAST_THREAD); t.start(); t.join()
assert "main_a" in W._main_times and "tail_b" not in W._main_times and "fast_c" not in W._main_times, W._main_times
W._times.update({"main_a": 5.0, "tail_b": 200.0, "fast_c": 150.0}); W._main_times["main_a"] = 5.0
assert [n for n, _ in W.slowest(5)] == ["main_a"], W.slowest(5)

# 2. the alarm text names main-loop steps first and the others as 'not in the loop'
got = []; W.alarm = lambda rule, subject, text, **k: got.append(text)
W.loop_alarm(130)
assert got and "main_a" in got[0] and "tail_b" in got[0] and got[0].index("main_a") < got[0].index("tail_b"), got
assert "not in the loop" in got[0], got

# 3. a refused read whose reason is a spent budget is not retried (3 tries and sleeps wasted ~33 s)
calls, slept = [], []
def fake_find(*a, **k): calls.append(1); raise R.remote.ReadRefused("GitHub read refused: skipped: no time left for GitHub (quick budget spent)")
R.remote.find_pr_repo, _f = fake_find, R.remote.find_pr_repo
_s, R.remote._sleep = R.remote._sleep, slept.append
try:
    try: R.remote.pr_where(5); assert False, "must raise"
    except R.remote.ReadRefused: pass
finally: R.remote.find_pr_repo = _f; R.remote._sleep = _s
assert len(calls) == 1 and not slept, (calls, slept)
print("ok")
