"""#5690: the watchdog's hot reload. A module seen for the first time causes no reload (unless its file changed after the previous pass), and the threads and locks
of gap_check, pc_down, console_now and merge_ok survive a reload. Run (CI and cloud only): python3 tools/runner/test_5690_reload_state.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # tests never write to the live .runs
os.environ["OREN_TEST"] = "1"
import importlib, shutil, sys, threading, time, types
from pathlib import Path
sys.argv.append("--dry-run"); HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import watchdog as W

# the two thread modules run from a copy, so a "file change" never touches the real runner files (tests run side by side)
d = Path(tempfile.mkdtemp(prefix="mods-test-")); sys.path.insert(0, str(d))
def write(name, src, at=None):
    p = d / f"{name}.py"; p.write_text(src, encoding="utf-8")
    if at is not None: os.utime(p, (at, at))
def copy(name):                                        # an old file: merged long before this process started
    shutil.copy(HERE / f"{name}.py", d / f"{name}.py"); os.utime(d / f"{name}.py", (time.time() - 3600,) * 2)
    sys.path.insert(0, str(d))                         # the watchdog reload above put the real folder first again
    sys.modules.pop(name, None); importlib.invalidate_caches(); m = importlib.import_module(name)
    assert Path(m.__file__).parent == d, m.__file__
    return m
logs = []
def passes(n=1):
    for _ in range(n): W.fresh(logs.append, d)
def reload_lines(): return [l for l in logs if l.startswith("reloaded")]

# ---- 1. first seen, file not changed: stamped, no reload ----
write("zz_first", "STATE = []\n", time.time() - 3600)
import zz_first
zz_first.STATE.append(1)
passes()
assert zz_first._loaded_mtime == (d / "zz_first.py").stat().st_mtime and not reload_lines() and zz_first.STATE == [1], (logs, zz_first.STATE)
print("ok first sight: stamped, no reload")

# ---- 2. first seen, but the file changed after the previous pass: it still reloads (#300) ----
write("zz_late", "STATE = []\n", time.time() - 3600)
import zz_late
zz_late.STATE.append(1)
write("zz_late", "STATE = []\nNEW = 1\n", time.time() + 5)       # merged after the last pass, before this first look
passes()
assert zz_late.NEW == 1 and len(reload_lines()) == 1, logs
logs.clear(); passes(); assert not reload_lines(), logs
# ... on the FIRST pass of a process: compared with the process start
def first_pass(name, at):
    write(name, "STATE = []\n", at); m = importlib.import_module(name); m.STATE.append(1)
    logs.clear(); passes(); return m
del sys._runner_fresh_at                                    # a new process
importlib.reload(W); start = sys._runner_fresh_at["t"]
assert not reload_lines() and first_pass("zz_before", start - 60).STATE == [1] and not reload_lines(), logs
del sys._runner_fresh_at
importlib.reload(W); start = sys._runner_fresh_at["t"]
assert first_pass("zz_after", start + 5).STATE == [] and len(reload_lines()) == 1, logs
print("ok a file changed since the previous pass / the process start reloads")
# the time of the previous pass survives reload_self
os.utime(d / "zz_after.py", (time.time() - 3600,) * 2); passes()
at = sys._runner_fresh_at["t"]
W = W.reload_self(W)
assert W._fresh_at["t"] == at, (W._fresh_at, at)
main_copy = types.ModuleType("__main__"); saved = sys.modules.pop("watchdog")      # the first reload_self of a __main__ loop imports a new 'watchdog'
try: assert W.reload_self(main_copy)._fresh_at["t"] == at
finally: sys.modules["watchdog"] = saved
print("ok the previous pass survives reload_self")

# ---- 3. the gap-check thread and the pc beater survive a reload ----
def alive(name): return [t for t in threading.enumerate() if t.name == name and t.is_alive()]
gap_check, pc_down = copy("gap_check"), copy("pc_down")
def start():
    gap_check.start_thread(types.SimpleNamespace(), lambda m: None, lambda *a: None, every=3600)
    pc_down.start_beater(interval=3600, runs=os.environ["RUNNER_RUNS"])
start()
assert len(alive("gap-check")) == 1 and len(alive("pc_beater")) == 1
for m in (gap_check, pc_down): importlib.reload(m)
start()
assert len(alive("gap-check")) == 1 and len(alive("pc_beater")) == 1, threading.enumerate()
print("ok one gap-check thread and one beater after a reload")

# ---- 5. several passes with a new module in between: no reload; a real file change: one full reload ----
logs.clear(); passes(2)
for i in range(3):
    write(f"zz_new{i}", "X = 1\n", time.time() - 3600); importlib.import_module(f"zz_new{i}"); passes(); start()
assert not reload_lines() and len(alive("gap-check")) == 1 and len(alive("pc_beater")) == 1, logs
write("zz_first", "STATE = []\nNEW = 2\n", time.time() + 10)
passes(3); start()
assert zz_first.NEW == 2 and len(reload_lines()) == 1 and "gap_check.py" in logs[-1] and "pc_down.py" in logs[-1], logs
assert len(alive("gap-check")) == 1 and len(alive("pc_beater")) == 1, threading.enumerate()
print("ok several passes, then one full reload, still one of each thread")

# ---- 4. a held lock stays held over importlib.reload (the console step reloads console_now on every pass) ----
import console_now, merge_ok
for mod, name in ((console_now, "_BUILDING"), (merge_ok, "_POST_LOCK")):
    lock = getattr(mod, name)
    assert lock.acquire(blocking=False)
    importlib.reload(mod)
    assert getattr(mod, name).locked(), name
    getattr(mod, name).release()
    assert not lock.locked(), name
print("ok held locks survive a reload")
