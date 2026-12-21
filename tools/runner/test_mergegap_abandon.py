"""#3855: the merge-gap tick was abandoned at the 120 s default every run (nothing written, nothing logged). Run: python3 tools/runner/test_mergegap_abandon.py"""
import os, sys, tempfile, json; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import watchdog as W, mergegap as MG
logs = []; W.log = logs.append

# 1. the step has the 240 s limit of the other slow steps
assert W.STEP_LIMITS.get("mergegap_tick", 0) >= 240, W.STEP_LIMITS.get("mergegap_tick")

# 2. an unreadable or cancelled PR read logs ONE line (it returned silently)
said, d = [], Path(tempfile.mkdtemp()) / "mergegap.json"
assert MG.tick(lambda *a: (1, ""), lambda *a, **k: (0, ""), lambda *a, **k: None, d, now=1000.0, read_prs=lambda: None, log=said.append) == []
assert len(said) == 1 and "PR" in said[0] and "unreadable" in said[0], said

# 3. repeated abandons of one step raise ONE alarm (at the 3rd), a good run starts the count again
import threading, time
alarms = []; W.alarm = lambda rule, subject, text, *a, **k: alarms.append((rule, subject, text))
W._abandoned.clear(); W._step_err.clear(); W._abandon_n.clear()
ev = threading.Event(); before = set(threading.enumerate())
def hang(): ev.wait(10)
for i in range(5):
    W._abandoned.clear()
    assert W.step("mg_test_tick", hang, limit=0.2) is None
ab = [a for a in alarms if a[0] == "STEP-ABANDON"]
assert len(ab) == 1 and "mg_test_tick" in ab[0][2], alarms
ev.set()
for t in set(threading.enumerate()) - before: t.join(5)   # #3860: join the abandoned step threads, no fixed sleep
W._abandoned.clear()
W.step("mg_test_tick", lambda: 1); assert W._abandon_n.get("mg_test_tick", 0) == 0
print("ok #3855")
