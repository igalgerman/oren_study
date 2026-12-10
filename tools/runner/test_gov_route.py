"""#3311: usage and capacity warnings go to the governor (never the owner / inspector), it acts, and an alarm (orchestrator only) follows if still true after 1 h.
Run: python3 tools/runner/test_gov_route.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
from pathlib import Path
import gov_route as G, usage_alarms as U, lane_count as L

RUNS = Path(os.environ["RUNNER_RUNS"]); T0 = 1_800_000_000; H = 3600
KINDS = ["OVERUSE", "UNDERUSE", "STOPPED", "IDLE", "BEHIND", "PACE", "PROJECTION"]   # overuse, underuse, zero lanes / nothing running, too many runs vs week budget (pace/projection)
for kind in KINDS:
    woke, alarms, owner = [], [], []
    st = {}
    f = [(kind, f"{kind} text", False)]
    # routed: the governor is woken, nobody else is told
    st = G.route(f, st, T0, wake=lambda k, t: woke.append(k), alarm=lambda *a, **k: alarms.append(a), runs=RUNS)
    assert woke == [kind] and alarms == [], (kind, woke, alarms)
    # acted on / still within the hour: no repeat wake, no alarm
    st = G.route(f, st, T0 + 1800, wake=lambda k, t: woke.append(k), alarm=lambda *a, **k: alarms.append(a), runs=RUNS)
    assert woke == [kind] and alarms == [], (kind, woke, alarms)
    # still true after 1 h: ONE alarm to the orchestrator path, naming the rule
    st = G.route(f, st, T0 + H + 60, wake=lambda k, t: woke.append(k), alarm=lambda *a, **k: alarms.append(a), runs=RUNS)
    assert len(alarms) == 1 and kind in alarms[0][0], (kind, alarms)
    st = G.route(f, st, T0 + H + 120, wake=lambda k, t: woke.append(k), alarm=lambda *a, **k: alarms.append(a), runs=RUNS)
    assert len(alarms) == 1, "one alarm per rule per hour, not per tick"
    # gone: state cleared, no alarm
    st = G.route([], st, T0 + 2 * H, wake=None, alarm=lambda *a, **k: alarms.append(a), runs=RUNS)
    assert kind not in st, st

# non-governor kinds (PLAN CHANGED info, STALE reading, IDLE-HELD) are not taken
assert not G.is_governor_kind("PLAN CHANGED") and not G.is_governor_kind("IDLE-HELD") and G.is_governor_kind("OVERUSE")

# usage_alarms.tick: a governor kind never reaches alarm() / the owner push on the first send
sent_alarm, pushes, woke = [], [], []
hist = [{"at": T0 - i * 1200, "week": 50.0, "busy": 0} for i in range(40)]
gv = {"week_pct": 50.0, "week_reset": T0 + 50 * H, "need": 0.5, "n_hi": 1, "lanes": 1, "b": 0.2, "b0": 0.1, "mode": "week-only"}
(RUNS / "governor.json").write_text(json.dumps(gv))
out = U.tick(tell=lambda t: pushes.append(t), log=lambda m: None, now=T0, send=lambda t: pushes.append(t), busy=0, hist=hist,
             alarm=lambda *a, **k: sent_alarm.append(a), live=None, frozen=False, frozen_s=lambda a, b: 0, wake=lambda k, t: woke.append(k))
assert any(t.startswith("UNDERUSE") for t in out), out
assert pushes == [] and sent_alarm == [] and "UNDERUSE" in woke, (pushes, sent_alarm, woke)

# express / hand-started runs (label manual + in-progress) count in the governor's running figure
iss = [{"number": 1, "labels": ["in-progress"]}] + [{"number": n, "labels": ["manual", "in-progress"]} for n in range(2, 7)] + [{"number": 9, "labels": ["manual"]}]
assert L.hand_started(iss) == [2, 3, 4, 5, 6], L.hand_started(iss)
(RUNS / "working.json").write_text(json.dumps({"at": T0, "n": 1, "labels": [1]}))
r = L.running_for_governor(RUNS, T0, 0, iss)
assert r["n"] == 6, r
print("ok")
