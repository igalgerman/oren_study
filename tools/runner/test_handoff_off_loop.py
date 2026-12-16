"""#3949: handoff_tick (many `hc` calls of 30 s each) must not hold the main loop: it runs as a background step, so a slow handoff
cannot push the loop over 120 s, and it is never started twice at once.
Run: python3 tools/runner/test_handoff_off_loop.py"""
import os, re, sys, tempfile, threading, time; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, runner as R

W.log = lambda *a: None; W.alarm = lambda *a, **k: None
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "watchdog.py"), encoding="utf-8").read()
assert 'bg_step("handoff_tick"' in src and not re.search(r'(?<!bg_)step\("handoff_tick"', src), "handoff_tick must run off the main loop (bg_step)"
print("ok handoff_tick is a bg step in the loop")

gate, started = threading.Event(), []
def slow(ts): started.append(1); gate.wait(5)
t0 = time.monotonic()
W.bg_step("handoff_tick", slow, []); W.bg_step("handoff_tick", slow, [])   # the second call must not start a second run
time.sleep(0.3)
assert time.monotonic() - t0 < 2, "bg_step blocked the caller"
assert len(started) == 1, f"handoff ran twice at once: {len(started)}"
gate.set(); W.join_bg(5)
print("ok a slow handoff does not block the caller and never runs twice")
