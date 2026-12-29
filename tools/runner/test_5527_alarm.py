"""#5527: running below allowed with startable work for 10 minutes raises one alarm that names the cause. Its clock is on disk, so a watchdog reload or restart does
not start it again; a replayed slow pass is named. A hung housekeeping is ended like a hung pass. Run: python3 tools/runner/test_5527_alarm.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import time
import watchdog as W, runner as R, passlog as PL, lane_count

got = []
W.alarm = lambda kind, key, text, *a, **k: got.append((kind, text))
W.gh_stale_tick = lambda *a, **k: False
W.live_idle_full = lambda: (9, 0, 12, {})      # 9 ready, nothing running
R.governor_now = lambda *a, **k: {"lanes": 12}
lane_count.started_recent = lambda *a, **k: []
lane_count.recent_start = lambda *a, **k: False
lane_count.full_at = lambda *a, **k: None

# the slow pass: it began and sits in the check of one pick
PL.begin(free_gb=4.8)
PL.step("fill").__enter__(); PL.step("pick #701").__enter__()
T = time.time()
W.idle_tick(T)
W.idle_tick(T + 5 * 60)
assert not [k for k, _ in got if k == "STARVE"], got
W.idle_tick(T + 11 * 60)
starve = [t for k, t in got if k == "STARVE"]
assert len(starve) == 1 and "12 allowed, 9 startable for 11 min" in starve[0] and "last pass not finished, in step 'pick #701'" in starve[0], got
W.idle_tick(T + 20 * 60)
assert len([k for k, _ in got if k == "STARVE"]) == 1, "once per episode, also across restarts"
W.live_idle_full = lambda: (0, 0, 12, {})      # recovered: the episode ends on disk too
W.idle_tick(T + 21 * 60); W.live_idle_full = lambda: (9, 0, 12, {}); W.idle_tick(T + 22 * 60)
assert len([k for k, _ in got if k == "STARVE"]) == 1, got
print("ok the idle clock survives a restart and names the slow pass")

# a housekeeping that hangs is ended at the same limit as a pass
(R.RUNS / "house.lock").write_text(f"{os.getpid()}\n\n{T - 3600:.0f}", encoding="utf-8")
killed, said = [], []
assert W.pass_lock_tick(T, kill=killed.append, say=lambda *a: said.append(a)) == "ended"
assert killed == [os.getpid()] and not (R.RUNS / "house.lock").exists() and "house.lock" in said[0][2], (killed, said)
print("ok #5527 alarm")

# the health heartbeat (#1223) tells a slow tick from a silent one (orchestrator note on #5527)
import beatcheck, health
health.tick(int(T), R.RUNS, snap=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
assert (R.RUNS / "health" / "health.running").read_text(encoding="utf-8") == str(int(T)), "a tick writes when it began"
def silent(running):
    told = []
    beatcheck.check(dict(step=lambda: None, beat=lambda: int(T), health_beat=lambda: int(T) - 3600, health_running=lambda: running, now=lambda: T, state={},
                         tell=lambda t: told.append(t) or 0, comment=lambda t: None, log=lambda m: None))
    return told[0]
assert "slow, not dead" in silent(int(T) - 120) and "slow, not dead" not in silent(None) and "slow, not dead" not in silent(int(T) - 7200)
print("ok #1223 slow or silent")
