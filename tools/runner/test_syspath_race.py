"""#3259: the watchdog's tail steps run in 4 threads at once. A step that REMOVES entries from the shared sys.path
(`sys.path[:] = ...`, `del sys.path[0]`) while another thread is inside its first `import` of a stdlib module makes
that import skip the stdlib entries at the end of the list: `ModuleNotFoundError: No module named 'shlex'` (goal_tick,
test_tick_real.py failed about 1 CI run in 3). Python walks the LIVE list, so the only safe change is an insert.
Here sys.path is a spy: owner_run_tick and the owner scripts' python() must not remove or shrink it, and the
step must still import its modules. Run: python3 tools/runner/test_syspath_race.py"""
import os, sys, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import watchdog as W

class Spy(list):
    """A sys.path that remembers every call that takes an entry away or moves the ones behind it."""
    def __init__(self, *a): super().__init__(*a); self.bad = []
    def __delitem__(self, i): self.bad.append("del"); super().__delitem__(i)
    def __setitem__(self, i, v):
        if isinstance(i, slice): self.bad.append("slice assignment")
        super().__setitem__(i, v)
    def remove(self, x): self.bad.append("remove"); super().remove(x)
    def pop(self, *a): self.bad.append("pop"); return super().pop(*a)
    def clear(self): self.bad.append("clear"); super().clear()

def with_spy(fn):
    real = sys.path; sys.path = spy = Spy(real)
    try: fn()
    finally: sys.path = real
    return spy.bad

# 1. the watchdog step (it imports tools/owner_run.py through tools/ on the path)
W.alarm = lambda *a, **k: None; W._orun["last"] = 0.0
bad = with_spy(W.owner_run_tick)
assert not bad, f"owner_run_tick changes sys.path under the other threads: {bad}"
assert "owner_run" in sys.modules, "owner_run_tick no longer imports owner_run"

# 2. the helper the owner scripts (and owner_run) use to print the python path
sys.path.insert(0, str(Path(W.HERE).parent / "owner_scripts")); import _py
bad = with_spy(lambda: _py.python())
assert not bad, f"_py.python() changes sys.path under the other threads: {bad}"
assert _py.python(), "python() printed nothing"
print("ok no sys.path removal (#3259)")
