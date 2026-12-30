"""#445: one failing tick step never skips the later steps. Each step runs through step(name, fn); its error is
logged once per error text per hour, and the beat file is written every tick. Run: python3 tools/runner/test_tick_steps.py"""
import os, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
import sys
from datetime import datetime
from zoneinfo import ZoneInfo
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, runner as R
from health_act import daily_due, il_day

# Exercise error handling even when several tick steps overlap on a loaded machine.
W.MAX_LIVE_STEPS = 99

# 1. the helper: an exception is logged once per error text per hour, the value or None comes back
logs = []; W.log = logs.append
W._step_err.clear()
def boom(): raise ValueError("bad")
assert W.step("x", lambda a: a + 1, 1) == 2
assert W.step("x", boom, now=1000) is None
assert W.step("x", boom, now=1000 + 60) is None              # same text within the hour: quiet
assert logs == ["step x failed: ValueError('bad')"], logs
W.step("x", boom, now=1000 + 3601)                            # an hour later: logged again
assert len(logs) == 2, logs
W.step("y", boom, now=1000 + 3602)                            # another step, same text: its own line
assert logs[-1] == "step y failed: ValueError('bad')", logs

# 2. a whole tick with fakes: canary_tick raises -> every later step still runs, the beat is written
ran = []
STEPS = ["fresh", "ghcache_tick", "windows", "check_windows", "qwin_tick", "resume_tick", "check_lanes", "check_intake",
         "check_control", "cleanup", "reap_tick", "stuck_tick", "net_due_tick", "conflicts_tick", "observer_tick",
         "ai_observer_tick", "nightly_tick", "parked_tick", "due_tick", "garden_tick", "issues_stuck_tick", "desks_tick",
         "canary_tick", "sync_tick", "alarm_tick", "trends_tick", "lock_tick", "orch_idle_tick",
         "game_retro_tick", "game_health_weekly_tick",      # #5974: they started two REAL headless claude runs that read the play log
         "game_health_canary_tick",     # #5721: it POSTs to the live site; a failed send adds a log line and fails section 3
         "console_probe_tick", "d1_meter_tick", "server_tick", "alive_tick", "backup_tick",
         "game_health_tick", "play_jobs_tick",  # skip live probes, backups and private play jobs
         "health_tick"]                 # #6672: its daily line depends on the wall clock
def rec(name):
    def f(*a, **k): ran.append(name); return [] if name == "windows" else None
    return f
for n in STEPS: setattr(W, n, rec(n))
def bad_canary(*a, **k): ran.append("canary_tick"); raise RuntimeError("canary broke")
W.canary_tick = bad_canary
W.game_health_canary_tick = lambda *a, **k: None     # the real one POSTs a canary to the live site: no network in a test (a failed send broke step 3)
W.OQ.answers_tick = lambda *a, **k: ran.append("answers_tick")
def bad_hc_json(*a, **k): raise OSError("hc gone")               # a failing step whose value later steps need
R.hc_json = bad_hc_json
beat = R.RUNS / "watchdog.beat"
logs.clear(); W._step_err.clear()
W.health_tick = lambda: None
W.tick(); W.join_bg()   # #2803: wait for the background tail groups
for n in ["canary_tick", "sync_tick", "alarm_tick", "trends_tick", "lock_tick", "orch_idle_tick", "check_control", "cleanup"]:
    assert n in ran, (n, ran)
# #6672: the real health job says its daily line from 08:00 Israel time on: a run that crossed that hour between the two ticks failed section 3
assert "health_tick" in ran, ("the real health job ran in a test", ran)
assert beat.exists(), "beat not written"
assert logs.count("step canary_tick failed: RuntimeError('canary broke')") == 1, logs
assert any(m.startswith("step all_windows failed") for m in logs), logs

# 3. A repeated error stays quiet whether or not the daily health alarm is due.
# Simulate the health step with its real schedule and an isolated clock.
israel = ZoneInfo("Asia/Jerusalem")
for hour in (7, 8):
    health_now = datetime(2026, 12, 30, hour, tzinfo=israel).timestamp()
    daily_log = f"alarm HEALTH-DAILY {il_day(health_now)}: board: daily health"
    def health_tick():
        if daily_due(health_now, {}):
            W.log(daily_log)
    W.health_tick = health_tick
    beat.write_text("0")
    ran.clear()
    n_logs = len(logs)
    W.tick(); W.join_bg()
    new_logs = [m for m in logs[n_logs:] if not m.startswith(("loop took ", "console views run "))
                and not (m.startswith("step ") and m.split(" ", 3)[2:3] == ["took"])]
    assert int(beat.read_text()) > 0 and "orch_idle_tick" in ran
    assert new_logs == ([daily_log] if hour == 8 else []), new_logs

# 3b. a test run's tick never posts to the live site (the daily game canary)
import game_canary, playlog
from pathlib import Path
real_home = playlog.HOME; playlog.HOME = Path(tempfile.mkdtemp(prefix="canary-test-"))   # nothing sent yet today
real_send = game_canary.urllib.request.urlopen; posted = []
game_canary.urllib.request.urlopen = lambda *a, **k: posted.append(a)
W.game_health_canary_tick()
assert posted == [], "a test run sent the live canary"
game_canary.urllib.request.urlopen = real_send; playlog.HOME = real_home

# 4. #1871: a step that hangs past its limit is abandoned with ONE log line; the loop goes on, the beat keeps moving,
#    the step name is in watchdog.step while it runs, and a slow (> 5 s) step logs 'step X took N s'
import threading, time
logs.clear(); W._step_err.clear()
release = threading.Event(); seen = {}
def hang():
    seen["step_file"] = (R.RUNS / "watchdog.step").read_text(encoding="utf-8")   # the name is on disk WHILE the step runs
    release.wait(30)
t0 = time.time()
assert W.step("hang_tick", hang, limit=1) is None
assert time.time() - t0 < 5, "the loop waited for a hung step"
assert seen["step_file"].split()[0] == "hang_tick", seen
ab = [m for m in logs if "hang_tick" in m]
assert len(ab) == 1 and "abandoned" in ab[0] and "1 s" in ab[0], logs
# the abandoned step is still running: the next tick does not start a second copy, and logs nothing new within the hour
assert W.step("hang_tick", hang, limit=1) is None and len([m for m in logs if "abandoned after" in m]) == 1, logs
release.set(); W._abandoned["hang_tick"][0].join(5)
ok = W.step("hang_tick", lambda: 7, limit=1); assert ok == 7, "a finished abandoned step runs again"
# a step that sleeps past its limit inside a whole tick: later steps run, the beat is fresh
def sleeper(*a, **k): ran.append("sleeper"); time.sleep(3)
W.sync_tick = sleeper; W.STEP_LIMITS["sync_tick"] = 1
ran.clear(); logs.clear(); beat.write_text("1")
t0 = time.time(); W.tick(); W.join_bg()   # #2803: wait for the background tail groups
assert time.time() - t0 < 30 and "alarm_tick" in ran and "orch_idle_tick" in ran, ran
assert int(beat.read_text()) > time.time() - 60, "the beat did not move"
assert any("step sync_tick abandoned" in m for m in logs), logs
# a slow (but within the limit) step is logged with its time
W.STEP_SLOW_S = 0.2; logs.clear()
assert W.step("slow_tick", lambda: time.sleep(0.5) or 3, limit=5) == 3
assert any(m.startswith("step slow_tick took ") for m in logs), logs
W.STEP_SLOW_S = 5; logs.clear(); W.step("fast_tick", lambda: 1); assert not logs, logs
# fresh (the module reloads) runs in the main thread, never in an abandonable worker
where = []; W.fresh = lambda *a, **k: where.append(threading.current_thread() is threading.main_thread())
W.sync_tick = lambda *a, **k: None; W.tick(); W.join_bg(); assert where == [True], where

# 5. a step hung for good: past STEP_HUNG_EXIT_S the loop exits (beatcheck restarts it) with watchdog.step naming the step
exits = []; W._exit = exits.append; logs.clear(); W._step_err.clear()
gate = threading.Event()
t_start = time.time()
assert W.step("stuck_tick", lambda: gate.wait(30), limit=1) is None          # abandoned, still running
beat.write_text("1")
assert W.step("stuck_tick", lambda: 1, now=t_start + 60) is None and not exits   # under the ceiling: skipped only
assert W.step("stuck_tick", lambda: 1, now=t_start + W.STEP_HUNG_EXIT_S + 5) is None
assert exits == [3], exits
assert (R.RUNS / "watchdog.step").read_text(encoding="utf-8").split()[0] == "stuck_tick"
assert beat.read_text() == "1", "the beat moved on the exit path"
assert any(m.startswith("step stuck_tick hung ") and "exiting so beatcheck restarts the loop" in m for m in logs), logs
gate.set(); W._abandoned["stuck_tick"][0].join(5); W._exit = os._exit

# every real tick step has a limit that fits under beatcheck's 5 min stale line
import beatcheck
assert W.STEP_HUNG_EXIT_S > beatcheck.STALE_S
assert W.STEP_LIMIT_S < beatcheck.STALE_S and all(v < beatcheck.STALE_S for v in W.STEP_LIMITS.values()), (W.STEP_LIMIT_S, W.STEP_LIMITS)
print("test_tick_steps: ok")
