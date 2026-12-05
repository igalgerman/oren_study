# #2282: "use it or lose it": week budget left + under 3 h to the reset -> lanes up even when a pass was skipped; short retry; idle alarm. python3 tools/runner/test_use_it.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import use_it as U

T = 1_800_000_000.0
def gv(**k): return {"lanes": 1, "n_hi": 3, "week_pct": 95.0, "week_reset": T + 3600, "stop": False, "why": "core", "rule": "core", **k}
CFG = {"governor_ceiling": 17}

# 5% left, 60 min to reset, 27 ready -> lanes raised to the ceiling in ONE pass (above n_hi too: the unused budget is lost)
g = U.apply(gv(), T, 27, CFG); assert g["lanes"] == 17 and g["rule"] == "use it or lose it" and "use it or lose it" in g["why"], g
assert U.apply(gv(), T, 4, CFG)["lanes"] == 4                                   # never more lanes than ready work
assert U.apply(gv(lanes=6), T, 3, CFG)["lanes"] == 6                            # never lowers
g = U.apply(gv(lanes=0, pace_brake=True), T, 9, CFG); assert g["lanes"] == 9 and not g.get("pace_brake")   # the pace brake does not waste the budget
# untouched: 3 h or more left, stop (5h / week hard stop), no budget left, nothing ready, unknown ready, no week reading
for x, r in [(gv(week_reset=T + 3 * 3600 + 1), 27), (gv(stop=True), 27), (gv(week_pct=100.0), 27), (gv(), 0), (gv(), None), (gv(week_pct=None), 27), (gv(week_reset=T - 5), 27)]:
    assert U.apply(x, T, r, CFG) == x, x
assert U.apply(gv(), T, 27, {**CFG, "use_it_h": 0}) == gv()                     # switched off

# the short retry: a skipped pass (rate limit / budget guard) is retried at once, every 60 s while the window is open and lanes are free
st, calls = {}, []
def retry(): calls.append(1)
lv = (27, 0, 17)                                                                 # ready, busy, lanes
st = U.retry_tick(T, gv(lanes=17), lv, st, retry, CFG); assert len(calls) == 1
st = U.retry_tick(T + 30, gv(lanes=17), lv, st, retry, CFG); assert len(calls) == 1      # not within 60 s
st = U.retry_tick(T + 61, gv(lanes=17), lv, st, retry, CFG); assert len(calls) == 2
U.retry_tick(T + 200, gv(lanes=17), (27, 17, 17), st, retry, CFG); assert len(calls) == 2  # all lanes busy: nothing to retry
U.retry_tick(T + 200, gv(week_reset=T + 5 * 3600, lanes=17), lv, {}, retry, CFG); assert len(calls) == 2   # window not open

# alarm: lanes allowed > 3, ready > 5, busy = 0 for over 10 min; the text has the usage read age
al = []
def alarm(rule, text): al.append((rule, text))
st = U.idle_tick(T, gv(lanes=17), (27, 0, 17), T - 70 * 60, {}, alarm)
assert not al                                                                   # the clock starts
st = U.idle_tick(T + 11 * 60, gv(lanes=17), (27, 0, 17), T - 59 * 60, st, alarm)
assert len(al) == 1 and "70 min" in al[0][1] or "59 min" in al[0][1], al        # age of the usage read is in the text
assert "27 ready" in al[0][1] and "17 lanes" in al[0][1], al
st = U.idle_tick(T + 12 * 60, gv(lanes=17), (27, 0, 17), T, st, alarm); assert len(al) == 1      # once, not every tick
for lv_, x in [((27, 1, 17), gv(lanes=17)), ((5, 0, 17), gv(lanes=17)), ((27, 0, 3), gv(lanes=3))]:   # busy, ready too low, lanes too low: clock resets
    s2 = U.idle_tick(T, x, lv_, T, {"idle0_since": T - 3600}, alarm); assert "idle0_since" not in s2, (lv_, s2)
# reacts within 2 min of a new usage read: the tick decides on a read younger than 2 min
assert U.fresh_read(T - 100, T) and not U.fresh_read(T - 130, T)
print("test_use_it: ok")

# wiring: one simulated governor pass, synthetic usage with 5% left and 60 min to the reset -> lanes started in that ONE pass (even from the pace brake)
sys.argv.append("--dry-run")
import runner as R, ghauth, json, time
g = R.use_it_step(gv(lanes=0, pace_brake=True), T, 27); assert g["lanes"] == R.CFG.get("governor_ceiling", 16) or g["lanes"] == 16 or g["lanes"] == min(27, int(R.CFG.get("governor_ceiling", 16))), g
# the owner-login route for the launch read: on while .runs/use_it_owner.json is valid
ghauth.RUNS = Path(os.environ["RUNNER_RUNS"]); (ghauth.RUNS / "use_it_owner.json").write_text(json.dumps({"until": time.time() + 100}))
env = {"GH_TOKEN": "x"}; ghauth.apply(["gh", "api"], env, tok=lambda: "app"); assert "GH_TOKEN" not in env, env
(ghauth.RUNS / "use_it_owner.json").write_text(json.dumps({"until": time.time() - 1}))
env = {}; ghauth.apply(["gh", "api"], env, tok=lambda: "app"); assert env["GH_TOKEN"] == "app", env
print("test_use_it wiring: ok")
