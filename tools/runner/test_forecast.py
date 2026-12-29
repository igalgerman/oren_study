"""#2875 the one week forecast from measured burn by cause (forecast.py) and its use in the governor pass. python3 tools/runner/test_forecast.py"""
import json, os, tempfile
from pathlib import Path

os.environ["OREN_TEST"] = "1"
RUNS = Path(tempfile.mkdtemp()); os.environ["RUNNER_RUNS"] = str(RUNS)
import forecast as F

H = 3600
T = 1_800_000_000.0

for entity, cause in (("#12 worker", "work"), ("#12 reviewer", "review"), ("#3 fix", "work"), ("orchestrator", "control"), ("inspector/sub:x", "control"),
                      ("executor", "control"), ("owner-task-2875", "owner"), ("governor", "background"), ("other", "other"), ("", "other")):
    assert F.cause_of(entity) == cause, (entity, F.cause_of(entity))

# 24 h of samples, 12 points, 2 busy lanes
hist = [{"at": T - 24 * H + k * H, "week": 20 + k * 0.5, "busy": 2} for k in range(25)]
pts, hours, busy = F.burned(hist, T)
assert (round(pts, 2), round(hours, 2), round(busy, 2)) == (12.0, 24.0, 2.0), (pts, hours, busy)
# the weekly reset inside the window is left out (never a negative burn)
reset = hist[:12] + [{"at": T - 12 * H + k * H, "week": k * 0.5, "busy": 2} for k in range(13)]
pts, hours, _ = F.burned(reset, T)
assert hours == 12.0 and pts > 0, (pts, hours)
# #3778 heavy last day before the reset, light use after it: the pace counts only the burn since the reset, so no OVERUSE
heavy = [{"at": T - 24 * H + k * H, "week": 60 + k * 3.0, "busy": 6} for k in range(12)]            # 3 %/h, boost hours of the old week
light = [{"at": T - 12 * H + k * H, "week": 0.1 * k, "busy": 1} for k in range(13)]                 # new week, 0.1 %/h
pts, hours, busy = F.burned(heavy + light, T)
assert abs(pts - 1.2) < 1e-9 and hours == 12.0 and busy == 1.0, (pts, hours, busy)
rr = F.measure([{"entity": "#1 worker", "day_pct": 3.0}], heavy + light, T)
assert rr is None or rr["total_h"] < 0.2, rr

rows = [{"entity": "#1 worker", "day_pct": 3.0}, {"entity": "#1 reviewer", "day_pct": 3.0}, {"entity": "orchestrator", "day_pct": 4.0}, {"entity": "inspector", "day_pct": 2.0}]
r = F.measure(rows, hist, T)
assert abs(r["total_h"] - 0.5) < 1e-9 and abs(r["lane_h"] - 0.25) < 1e-3 and abs(r["base_h"] - 0.25) < 1e-3 and abs(r["cost"] - 0.125) < 1e-3, r
assert set(r["by_cause"]) == {"work", "review", "control"}, r
# never a guess: too little time, too few points, no table, no busy lane
assert F.measure(rows, hist[-6:], T) is None
assert F.measure(rows, [{**h, "week": 20} for h in hist], T) is None
assert F.measure([], hist, T) is None
assert F.measure(rows, [{**h, "busy": 0} for h in hist], T) is None

# rates: measured and saved; later (young week after the reset) the last good ones are carried, up to 7 days
(RUNS / "usage_by_entity.json").write_text(json.dumps({"at": T, "rows": rows}), encoding="utf-8")
assert F.rates(hist, T, RUNS)["source"] == "measured"
young = [{"at": T + 30 * H, "week": 1, "busy": 1}]
c = F.rates(young, T + 10 * H, RUNS)
assert c["source"] == "carried" and abs(c["cost"] - r["cost"]) < 1e-9, c
# #4036: a carried cost can stay only CARRIED_S (24 h); after that the stated safe default replaces it, base_h stays
c = F.rates(young, T + 30 * H, RUNS)
assert c["source"] == "default" and c["cost"] == F.DEFAULT_COST and abs(c["base_h"] - r["base_h"]) < 1e-9, c
# #4036: a stale carried cost far above the measured range (1.75 %/h vs 0.6) is capped at the safe default
(RUNS / F.SAVED).write_text(json.dumps({**r, "cost": 1.75}), encoding="utf-8")
c = F.rates(young, T + 2 * H, RUNS)
assert c["source"] == "carried" and c["cost"] == F.DEFAULT_COST, c
(RUNS / F.SAVED).write_text(json.dumps(r), encoding="utf-8")
assert F.rates(young, T + 9 * 86400, RUNS) is None
# #6592 burn by cause never adds up to more than the meter moved: what this PC does not record is "unknown", not split over the known causes
sp = {"calibrated": True, "burn": 12.0, "unexplained": 6.0}
u = F.measure(rows, hist, T, unseen=F.unrecorded(sp))
assert abs(u["by_cause"]["unknown"] - 0.25) < 1e-3 and abs(sum(u["by_cause"].values()) - u["total_h"]) < 1e-3, u
assert abs(u["by_cause"]["work"] - 0.0625) < 1e-3 and abs(u["lane_h"] - 0.125) < 1e-3 and abs(u["base_h"] - 0.375) < 1e-3, u
assert "unknown 0.25" in F.causes_line(u), F.causes_line(u)
# #6592 old rates (the meter moved too little since to split anything) are not shown as the burn by cause of now
(RUNS / F.SAVED).write_text(json.dumps(r), encoding="utf-8")
slow = [{"at": T + 17 * H - 13 * H + k * H, "week": 31 + (k == 13), "busy": 1} for k in range(14)]      # 1 point in 13 h
c = F.rates(slow, T + 17 * H, RUNS)
assert c["source"] == "carried" and F.causes_line(c).startswith("unknown") and "%/h" not in F.causes_line(c), (c, F.causes_line(c))
assert "burn by cause: unknown" in F.line(F.view(32.0, T + 80 * H, T + 17 * H, c, 96.0), c)
assert F.causes_line(r).endswith("%/h")
# calibration factors of the governor agent
s = F.scaled(r, 2.0, 0.5)
assert abs(s["base_h"] - 2 * r["base_h"]) < 1e-9 and abs(s["cost"] - 0.5 * r["cost"]) < 1e-9 and F.scaled(None) is None

# ONE view: the daily lanes and the weekly end use the same two numbers
v = F.view(40.0, T + 80 * H, T, r, 96.0)
assert abs(v["recent"] - (40 + 0.5 * 80)) < 0.1 and abs(v["no_lanes"] - (40 + 0.25 * 80)) < 0.1, v
assert abs(F.project(40.0, 80, v["base_h"], v["cost"], v["lanes_that_fit"]) - 96.0) < 1e-6, v        # the lanes that fit end exactly on the target
assert F.view(None, T + H, T, r, 96) is None and F.view(40, T - H, T, r, 96) is None and F.view(40, T + H, T, None, 96) is None
assert "target 96%" in F.line(v, r) and "burn by cause" in F.line(v, r) and F.line(None) == "forecast: no measured burn yet"

# in the runner: the measured numbers replace the fit constants and give the weekly projection
import runner as R
R.CFG["owner_margin"] = {"enabled": False}      # the owner's busy-day margin has its own test (test_owner_days.py)
gv = R.forecast_step({"week_pct": 40.0, "week_reset": T + 80 * H, "week_projected": 134.0}, r, T)
assert abs(gv["week_projected"] - v["recent"]) < 1e-9 and gv["slope_projected"] == 134.0 and gv["week_slope"] == "measured 24 h", gv
assert R.forecast_step({"week_pct": None}, r, T) == {"week_pct": None}
line = R.decision_line({"lanes": 2, "why": "w", "b0": 0.25, "b": 0.12, "rates": r}, 1)
assert "base burn 0.25%/h (measured)" in line and "lane 0.12%/h (measured)" in line, line
# the overuse alarm speaks the same number, and never advises a weaker model or effort (quality first)
import usage_alarms as U
g = {"week_pct": 60.0, "week_reset": T + 80 * H, "need": 0.1, "b": 0.125, "b0": 0.6, "n_hi": 4, "lanes": 1, "n_lo": 1, "rates": r, "week_projected": 121.0, "week_slope": "measured 24 h"}
found, _ = U.evaluate(g, 1, hist, T, {})
text = dict((rule, t) for rule, t, _ in found)["OVERUSE"]
assert "121%" in text and "measured burn" in text and "never a weaker model" in text and "or the model/effort" not in text, text
# #4154: a burst (high short slope) with a fine week forecast and today under its allowance is a note; a high forecast is the alarm
burst = [{"at": T - 8 * H + k * H, "week": 50 + k * 1.25, "busy": 2} for k in range(9)]      # +10 % in 8 h: the short slope reaches 160 %
gb = {"week_pct": 60.0, "week_reset": T + 80 * H, "need": 0.1, "b": 0.125, "b0": 0.6, "n_hi": 4, "lanes": 2, "n_lo": 1, "week_projected": 85.0, "auto": {"limit": 20.0}}
fb, _ = U.evaluate(gb, 2, burst, T, {})
ov = [(t, i) for rule, t, i in fb if rule == "OVERUSE"]
assert len(ov) == 1 and ov[0][1] is True and "Note only" in ov[0][0], ov      # info only: the router and the pushes skip it
hi, _ = U.evaluate({**gb, "week_projected": 130.0}, 2, burst, T, {})
assert [i for rule, t, i in hi if rule == "OVERUSE"] == [False], hi              # a high forecast: the real alarm
big, _ = U.evaluate({**gb, "auto": {"limit": 5.0}}, 2, burst, T, {})
assert [i for rule, t, i in big if rule == "OVERUSE"] == [False], "today over its allowance: the alarm stays"
print("test_forecast: ok")
