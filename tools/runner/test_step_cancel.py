"""#3669: issues_stuck_tick hung 16-18 min (the loop abandoned it at 120 s, but the abandoned thread went on with one gh call after the other until
the 15 min hung-exit restarted the whole watchdog). A step that is cut off now STOPS: its later gh calls end at once, its alarm sends do not wait
for the alarm lock. Run: python3 tools/runner/test_step_cancel.py"""
import os, sys, tempfile, threading, time, subprocess; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, runner as R, stuck

logs = []; W.log = logs.append
W._abandoned.clear(); W._step_err.clear()

# 1. issues_stuck_tick with a hanging GitHub call: the loop is not held past the step limit (Acceptance 1) ...
release, started, calls = threading.Event(), threading.Event(), []
def fake_run(argv, **k):
    calls.append(list(argv)); started.set()
    if len(calls) == 1: release.wait(30)               # the first GitHub call hangs
    return subprocess.CompletedProcess(argv, 0, "[]", "")
R.subprocess.run = fake_run
stuck._st.clear()
t0 = time.time()
assert W.step("issues_stuck_tick", W.issues_stuck_tick, limit=1) is None
assert time.time() - t0 < 5, "the loop waited for the hung step"
assert started.is_set()
ab = [m for m in logs if "issues_stuck_tick" in m]
assert len(ab) == 1 and "abandoned after 1 s" in ab[0], logs       # Acceptance 3: the cut-off step is logged with its name

# 2. ... and once the hang is over, the abandoned step makes NO further GitHub call and ends at once (it used to run on for minutes)
n_before = len(calls)
release.set()
W._abandoned["issues_stuck_tick"][0].join(5)
assert not W._abandoned["issues_stuck_tick"][0].is_alive(), "the abandoned step is still running"
assert len(calls) == n_before, f"the abandoned step went on with {len(calls) - n_before} more gh call(s): {calls[n_before:]}"

# 3. the next loop starts the step again (no 'still running' skip), with a fresh cancel flag
stuck._st.clear(); calls.clear()
W.step("issues_stuck_tick", W.issues_stuck_tick, limit=5)
assert calls, "the step did not run again after the abandoned run ended"
assert not any("from an abandoned run" in m for m in logs), logs

# 4. Acceptance 3: a step that fails is logged with its name and the steps after it still run (same group, same thread)
logs.clear(); ran = []
def bad(): raise ValueError("boom")
W._step_err.clear()
W.step("issues_stuck_tick", bad)
W.step("run_cap_tick", lambda: ran.append("run_cap_tick"))
assert logs == ["step issues_stuck_tick failed: ValueError('boom')"], logs
assert ran == ["run_cap_tick"], ran

# 5. a cut-off step in a tail group: the steps after it in the group still run
hang = threading.Event(); order = []
def hang_fn(): hang.wait(30)
W._tail_steps = lambda: [("issues_stuck_tick", hang_fn), ("run_cap_tick", lambda: order.append("run_cap_tick"))]
W.STEP_LIMITS["issues_stuck_tick"] = 1
logs.clear(); W._abandoned.clear(); W._bg.clear()
W.run_tail(); W.join_bg(10)
hang.set()
assert order == ["run_cap_tick"], order
assert any("step issues_stuck_tick abandoned" in m for m in logs), logs

# 6. the alarm lock is never waited for without end: another thread holding it for long makes tell() give up with a log line
W.ALARM_LOCK_S = 0.3
holder, free = threading.Event(), threading.Event()
def hold():
    with W._alarm_lock: holder.set(); free.wait(10)
th = threading.Thread(target=hold); th.start(); holder.wait(5)
logs.clear(); t0 = time.time()
r = W.tell("STUCK ISSUES (watchdog, #280): #1 (7 h, missing: ready-for-agent)")
assert time.time() - t0 < 3 and r is None, (r, time.time() - t0)
assert any("alarm lock busy" in m for m in logs), logs
r2 = W.alarm("X", "", "text")
assert r2 is None and time.time() - t0 < 5
free.set(); th.join(5)

# 7. a loop over the limit is written to watchdog.log with the slow steps named (the live check reads one hour of watchdog.log)
logs.clear(); W.alarm = lambda *a, **k: None
W._times.clear(); W._main_times.clear(); W._times.update({"issues_stuck_tick": 120.0, "sos_tick": 30.0}); W._main_times["issues_stuck_tick"] = 120.0   # #3949: sos_tick is a tail step
W.loop_alarm(150)
assert any("loop took 150 s" in m and "issues_stuck_tick 120 s" in m for m in logs), logs
logs.clear(); W.loop_alarm(60)
assert logs == ["loop took 60 s (limit 120 s)"], logs      # #4587: every pass is logged, no slow-step text
print("test_step_cancel: OK")
