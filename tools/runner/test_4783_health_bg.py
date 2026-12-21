"""#4783: health_tick runs on its own background thread every loop (not in the slow tail groups, where one group pass took 18-23 min and the
health beat went stale), with a 240 s limit. Run: python3 tools/runner/test_4783_health_bg.py"""
import os, sys, tempfile, inspect; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W

tail = [n for g in W.TAIL_GROUPS for n, _ in g]
assert "health_tick" not in tail, "health_tick must not run in the slow tail groups (#4783)"
assert "health_tick" not in [n for n, _ in W._tail_steps()], "health_tick must not be a tail step (#4783)"
assert "health_tick" in W.BG_STEPS, W.BG_STEPS
assert W.STEP_LIMITS.get("health_tick") == 240, W.STEP_LIMITS.get("health_tick")
src = inspect.getsource(W)
assert 'bg_step("health_tick", health_tick)' in src, "the main loop starts health_tick on its own thread every loop"
print("test_4783_health_bg: OK")
