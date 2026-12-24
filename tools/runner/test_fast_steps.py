"""#3747: the lane-count step and the board step run on their own thread (the fast pass), so a slow step (conflicts, sos, console views)
never makes working.json or board.json older than a minute. Run: python3 tools/runner/test_fast_steps.py"""
import os, sys, tempfile, threading, time; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, runner as R

W.log = lambda *_a, **_k: None
_real_tile_age = W.tile_age_tick   # section 3 needs the real one (section 2 stubs every fast step)

# 1. the fast pass holds the two every-minute steps, and the slow tail does not hold them a second time (so the fast thread is the only board writer)
names = [n for n, _ in W.FAST_STEPS]
assert names == ["lane_count_tick", "needs_you_tick", "board_tick", "tile_age_tick", "board_check_tick", "console_views_kick", "jobq_kick"], names   # #4980: + the needs-you refresh and the console views kick
tail = {n for g in W.TAIL_GROUPS for n, _ in g}
assert not (set(names) & tail), sorted(set(names) & tail)

# 2. a slow step (a stub that blocks) does not delay them: while it runs through the real step(), the fast pass keeps running. No clock thresholds:
#    the stub blocks until every fast step has run 5 times, or fails after a 30 s safety limit.
ran = {n: [] for n in names}
done = threading.Event()
def record(n):
    def f(*a, **k):
        ran[n].append(time.time())
        if all(len(v) >= 5 for v in ran.values()): done.set()
    return f
for n in names: setattr(W, n, record(n))
W.FAST_STEPS = tuple((n, getattr(W, n)) for n in names)
W.FAST_EVERY_S = 0.02
W.start_fast()
W.step("slow_stub_tick", lambda: done.wait(30), limit=60)
assert done.is_set(), f"the fast steps did not run while the slow step was running: {({n: len(v) for n, v in ran.items()})}"

# 3. start_fast never starts a second thread
before = threading.active_count(); W.start_fast(); W.start_fast()
assert threading.active_count() == before, "a second fast thread was started"

# 4. a failing fast step does not stop the other one
n_ok = len(ran["board_tick"])
def boom(*a, **k): raise RuntimeError("boom")
W.FAST_STEPS = (("lane_count_tick", boom),) + W.FAST_STEPS[1:]
time.sleep(0.4)
assert len(ran["board_tick"]) > n_ok, "board_tick stopped after lane_count_tick failed"
W.stop_fast()
print("test_fast_steps: ok")

# 3. #3748: tile_age_tick raises ONE alarm per change of the stale set, and none while every tile is fresh
import json as _j, pathlib as _p
_b = {"tiles": [{"key": "week", "value": 5, "unknown": False, "at": time.time() - 7200, "stale": True}, {"key": "needs_you", "value": 0, "unknown": False, "at": time.time()}]}
(_p.Path(R.RUNS) / "board.json").write_text(_j.dumps(_b), encoding="utf-8")
_al = []; W.alarm = lambda *a, **k: _al.append(a)
W._ta["keys"] = ""; _real_tile_age(); _real_tile_age()
assert len(_al) == 1 and "week" in _al[0][-1], _al
_b["tiles"][0]["stale"] = False; _b["tiles"][0]["at"] = time.time(); (_p.Path(R.RUNS) / "board.json").write_text(_j.dumps(_b), encoding="utf-8")
_real_tile_age(); assert len(_al) == 1 and W._ta["keys"] == "", "fresh tiles: no alarm, and the set is cleared"
print("tile_age_tick ok")
