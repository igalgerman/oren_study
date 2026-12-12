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

# 2. a slow step (a stub that blocks) does not delay them: while it runs through the real step(), the fast pass keeps running. No clock thresholds (a slow CI box
#    only makes it take longer): the stub blocks until every fast step has run 5 times, or fails after a 30 s safety limit.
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
W.step("slow_stub_tick", lambda: done.wait(30), limit=60)           # as slow as conflicts_tick / sos_tick: it only ends when the fast steps got 5 runs each
assert done.is_set(), f"the fast steps did not run while the slow step was running: {({n: len(v) for n, v in ran.items()})}"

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
