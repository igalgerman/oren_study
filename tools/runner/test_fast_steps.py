"""#3602: the lane-count step, the board step and the usage-read check run on their own thread (the fast pass), so a slow step (conflicts, sos, console views)
never makes working.json, board.json or the usage check older than a minute. Run: python3 tools/runner/test_fast_steps.py"""
import os, sys, tempfile, threading, time, json; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, runner as R

W.log = lambda *_a, **_k: None

# 1. the fast pass holds the three every-minute steps, and the slow tail does not hold them a second time
names = [n for n, _ in W.FAST_STEPS]
assert names == ["lane_count_tick", "board_tick", "usage_read_tick", "tile_age_tick"], names
tail = {n for g in W.TAIL_GROUPS for n, _ in g}
assert not (set(names) & tail), sorted(set(names) & tail)

# 2. a slow step (a stub that sleeps) does not delay them: while it runs through the real step(), the fast pass runs again and again
ran = {n: [] for n in names}
for n in names: setattr(W, n, (lambda n: lambda *a, **k: ran[n].append(time.time()))(n))
W.FAST_STEPS = tuple((n, getattr(W, n)) for n in names)
W.FAST_EVERY_S = 0.05
W.start_fast()
t0 = time.time()
W.step("slow_stub_tick", lambda: time.sleep(1.0), limit=5)         # as slow as conflicts_tick / sos_tick
took = time.time() - t0
assert took >= 1.0, took
for n in names:
    inside = [t for t in ran[n] if t0 <= t <= t0 + took]
    assert len(inside) >= 5, f"{n} ran {len(inside)} times while the slow step slept {took:.1f} s"
    gaps = [b - a for a, b in zip(inside, inside[1:])]
    assert not gaps or max(gaps) < 0.5, f"{n}: longest gap {max(gaps):.2f} s inside the slow step"

# 3. start_fast never starts a second thread (also after a reload of the module)
before = threading.active_count(); W.start_fast(); W.start_fast()
assert threading.active_count() == before, "a second fast thread was started"

# 4. a failing fast step does not stop the others (step() isolates it)
n_ok = len(ran["board_tick"])
def boom(*a, **k): raise RuntimeError("boom")
W.FAST_STEPS = (("lane_count_tick", boom),) + W.FAST_STEPS[1:]
time.sleep(0.4)
assert len(ran["board_tick"]) > n_ok, "board_tick stopped after lane_count_tick failed"
W.stop_fast()
print("test_fast_steps: ok")
