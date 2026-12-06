"""#2579 usage alarm projection: recent slope window, median K, cloud runs labelled estimated.
Replays the shape of the 6 Dec numbers (synthetic points, no play data): a burst earlier in the day, calm in the last 8 h.
Run: python3 tools/runner/test_slope_window.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import pace as P, usage_split as SP, usage_alarms as U

H = 3600; T0 = 1_800_000_000
RESET = T0 + 60 * H
# week at now = 60 %. The last 24 h: 19 points in the first 16 h (the 8-lane burst), 2 points in the last 8 h.
def wk(h_ago):                       # week % h_ago hours before now, hourly samples
    return 60.0 - (2.0 * min(h_ago, 8) / 8 if h_ago <= 8 else 2.0 + 19.0 * (h_ago - 8) / 16)
hist = [{"at": T0 - h * H, "week": wk(h), "busy": 8} for h in range(24, -1, -1)]

# 1. default window = 8 h: the projection follows the calm slope (~75 %), not the burst (the 24 h slope gives ~113 %)
p, name = P.slope_projection(hist, 60.0, RESET, T0)
assert 73 <= p <= 77 and name == "8 h slope", (p, name)
p24, name24 = P.slope_projection(hist, 60.0, RESET, T0, span=24 * H)
assert 110 <= p24 <= 116 and name24 == "24 h slope", (p24, name24)
# configurable: usage_slope_h
assert P.slope_span({"usage_slope_h": 12}) == 12 * H and P.slope_span({}) == 8 * H
# too few hours of samples for the window: no slope
assert P.slope_projection([h for h in hist if h["at"] >= T0 - 4 * H], 60.0, RESET, T0) == (None, "")

# 2. K = the median of the days, not the max
samples = {"a": [1000, 5.0], "b": [900, 5.0], "c": [2000, 5.0], "d": [1100, 5.0]}      # 200, 180, 400 (outlier), 220
k, days = SP.units_per_pct(samples)
assert k == 210.0 and days == 4, (k, days)
assert SP.units_per_pct({"a": [1000, 5.0], "b": [500, 5.0], "c": [2000, 5.0]}) == (200.0, 3)      # odd count: the middle one
assert SP.units_per_pct({}, override=123) == (123.0, None)

# 3. the alarm names cloud runs as estimated when the usage is partly the run-minute proxy
gv = {"week_pct": 60.0, "week_reset": RESET, "need": 0.5, "n_hi": 4, "lanes": 4, "b": 0.2, "b0": 0.1, "mode": "week-only"}
cfg = {**U.CFG, "overuse": 70.0}
f, _ = U.evaluate(gv, 4, hist, T0, {}, cfg=cfg, split="[cloud]", estimated=True)
t = dict((r, x) for r, x, _ in f)["OVERUSE"]
assert "estimated" in t and "run-minute" in t, t
f, _ = U.evaluate(gv, 4, hist, T0, {}, cfg=cfg)
assert "estimated" not in dict((r, x) for r, x, _ in f)["OVERUSE"]
print("ok #2579")
