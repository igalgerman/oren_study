"""#5068 (pure: imports ghcache only): a step names its slowest call. ghcache.waiting times a call inside a step (thread-local _TICK.waits); slow_text says which call a step
is still waiting for (an abandoned step) or which finished call was slowest. Run: python3 tools/runner/test_5068_waits_pure.py"""
import os, sys, tempfile, threading, time
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ghcache as G

def fresh(): return {"s": 0.0, "what": "", "live": {}}

# 1. outside a step (no waits): the call runs, nothing is recorded, no text
G._TICK.waits = None
with G.waiting("gh api x"): pass
assert G.slow_text(None) == ""

# 2. finished calls: the slowest one is named; a faster one after it does not replace it
w = G._TICK.waits = fresh()
with G.waiting("gh api repos/a/b/issues"): time.sleep(0.3)
with G.waiting("http POST state"): time.sleep(0.05)
t = G.slow_text(w)
assert t.startswith("slowest call gh api repos/a/b/issues "), t
assert not w["live"], "no call left in flight"

# 3. an abandoned step: the call it is still inside is named with how long it waits (it beats an earlier, shorter finished call)
w = G._TICK.waits = fresh(); gate, entered = threading.Event(), threading.Event()
def stuck():
    G._TICK.waits = w
    with G.waiting("http GET cmds"): entered.set(); gate.wait(5)
th = threading.Thread(target=stuck); th.start(); entered.wait(2)
with G.waiting("git fetch -q"): pass
t = G.slow_text(w, now=time.time() + 40)
assert t == "waiting for http GET cmds for 40 s" or t.startswith("waiting for http GET cmds for 4"), t
time.sleep(0.1); gate.set(); th.join()
assert "slowest call http GET cmds" in G.slow_text(w), G.slow_text(w)

# 4. no timed call at all: the text says so (the time went in the step's own code or a lock)
assert "no timed call" in G.slow_text(fresh())
G._TICK.waits = None
print("ok #5068 step waits: slowest call named, in-flight call named, none said")
