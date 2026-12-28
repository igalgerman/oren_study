# #2228: BEHIND raises the lane count toward the shortfall, only while the GitHub budget guard is open. python3 tools/runner/test_behind_fix.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import behind_fix as B

def gv(**k): return {"lanes": 2, "n_hi": 8, "need": 1.0, "b": 0.2, "why": "core", "rule": "core", **k}
CFG = {"governor_ceiling": 16}
# BEHIND (burn 0.2 of 1.0 needed, 0.2%/h per lane -> +4 lanes), guard open -> more lanes, never above n_hi / ready
g, note = B.apply(gv(), 0.2, 20, "normal", "", CFG); assert g["lanes"] == 6 and g["rule"] == "behind +4" and "BEHIND" in g["why"], g
g, _ = B.apply(gv(n_hi=4), 0.2, 20, "normal", "", CFG); assert g["lanes"] == 4                # never above n_hi
g, _ = B.apply(gv(), 0.2, 3, "normal", "", CFG); assert g["lanes"] == 3                       # never more lanes than ready work
g, _ = B.apply(gv(n_hi=30), 0.0, 99, "normal", "", {"governor_ceiling": 5}); assert g["lanes"] == 5   # config ceiling
# guard closed -> no change, one reason line naming the guard
for lv in ("slow", "critical"):
    g, note = B.apply(gv(), 0.2, 20, lv, "app:core", CFG); assert g["lanes"] == 2 and "guard" in note and "app:core" in note, note
# not BEHIND / stop / brake / no data -> untouched, no note
for args in [(gv(), 0.6, 20), (gv(), None, 20), (gv(stop=True), 0.2, 20), (gv(pace_brake=True), 0.2, 20), (gv(need=0), 0.0, 20), (gv(), 0.2, 0)]:
    g, note = B.apply(*args[:3], "normal", "", CFG); assert g == args[0] and note is None, (args, g, note)
# the reason line is logged once per hour
st = {}
assert B.once("guard x", st, 1000) and not B.once("guard x", st, 1500) and B.once("guard x", st, 1000 + 3601)
print("test_behind_fix: ok")
