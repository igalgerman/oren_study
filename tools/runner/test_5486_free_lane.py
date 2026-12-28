# #5486: a lane stays empty while tasks are ready, and usage is left unused. python3 tools/runner/test_5486_free_lane.py
import os, tempfile; os.environ["OREN_TEST"] = "1"
import json
import auto_lanes, dot_snapshot, reason, usage_alarms

NOW = 1_800_000_000

# ---- a pass that started something but left a lane free records why (before: the reason was blank, the idle alarm could not say it)
runs = tempfile.mkdtemp(prefix="runs-test-")
rs = reason.classify({"lanes": 3}, 19, {}, ["start-checks"], "", "", "", False, False, busy=2, started=1, timed=["start-checks"])
assert rs["code"] == "TIME-LIMIT", rs
dot_snapshot.write_pass(runs, 19, 1, rs["text"], now=NOW, code=rs["code"], free=1)
why = reason.alarm_why(runs, "", now=NOW + 600)
assert why.startswith("TIME-LIMIT"), why
d = json.load(open(os.path.join(runs, "pass.json")))
assert d["idle_cause"] == "", "a pass that started work is still 'started' for gap_check.pass_wait and the board"
# every lane filled: nothing is recorded
dot_snapshot.write_pass(runs, 19, 1, rs["text"], now=NOW, code=rs["code"], free=0)
assert reason.alarm_why(runs, "none", now=NOW + 60) == "none"
# picks the time limit left unread are named, also with other ready work behind them
rs = reason.classify({"lanes": 3}, 19, {7: "time-limit"}, [], "", "", "", False, False, busy=2, started=1)
assert rs["code"] == "TIME-LIMIT" and rs["issues"] == [7], rs
# started, a lane free, no refusal: never says 'nothing started'
rs = reason.classify({"lanes": 3}, 19, {}, [], "", "", "", False, False, busy=2, started=1)
assert rs["code"] == "NO-START" and "1 started" in rs["text"] and "nothing started" not in rs["text"], rs

# ---- usage far below today's share: the plan goes up; if something holds the count below the plan, LANES-SHORT alarms
WEEK_RESET = NOW + 3 * 86400 + 6 * 3600      # NOW = 18 h into a pace day
gv = {"week_pct": 50.0, "week_reset": WEEK_RESET, "lanes": 3, "n_lo": 1, "n_hi": 8, "stop": False, "why": "core"}
hist = [{"at": NOW - 19 * 3600, "week": 49.0}]
out = auto_lanes.apply(gv, 3, hist, NOW, {"rates": {"cost": 0.1, "base_h": 0.1, "source": "test"}, "step": 8}, prev=3)
assert out["auto"]["far_below"] is True, out["auto"]
assert 3 < out["lanes"] <= 8, "usage far below the share raises the count, inside the bounds: " + out["why"]
assert "\n" not in out["why"]
on_share = auto_lanes.apply({**gv, "week_pct": 61.0}, 3, hist, NOW, {"step": 8}, prev=3)
assert on_share["auto"]["far_below"] is False, on_share["auto"]

def alarms(held_lanes, far):
    g = {"lanes": held_lanes, "auto": {"lanes": 6, "need_lanes": 1, "far_below": far}}
    st = {}
    for t in (NOW, NOW + 31 * 60):
        found, st = usage_alarms.evaluate(g, held_lanes, [], t, st, live=(19, held_lanes, held_lanes))
    return [r for r, _, _ in found]

assert "LANES-SHORT" in alarms(3, True), "a cap holds 3 while the plan wants 6 and today is far below the share"
assert "LANES-SHORT" not in alarms(3, False)
assert "LANES-SHORT" not in alarms(6, True), "the count is raised: no alarm"
print("ok #5486 free lane")
