"""#4466: the lane limit is PACED: the day's share is spread over the day, a day that sat idle does not dump its unused room into a late burst of lanes;
zero workers stays allowed when the weekly budget requires it. Run: python3 tools/runner/test_4466_lane_pace.py"""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-pace-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys; sys.argv.append("--dry-run")
import auto_lanes as A
import runner as r; r.FACTORY_MAX = 100

H, D = 3600, 86400
RESET = 1_800_000_000
START = RESET - 7 * D
def S(at, week, busy=0): return {"at": at, "week": week, "busy": busy, "stages": 0}
def core(week, **kw): return {"lanes": 3, "stop": False, "n_lo": 1, "n_hi": 12, "week_pct": week, "week_reset": RESET, "why": "w", **kw}
RATES = {"base_h": 0.0, "cost": 0.5, "source": "test"}
G = {"step": 12, "ceiling": 12, "target": 99, "reserve": 3, "rates": RATES}
def lanes(now, week, w0, **kw):
    hist = [S(START + 2 * D, w0), S(now - 60, week)]
    return A.apply(core(week, **kw), 3, hist, now, G, prev=None)["lanes"]

day3 = START + 2 * D          # a pace day starts here (the reset's time of day), day 3 of 7, limit (96 - 30) / 5 days = 13.2 points
even = lanes(day3 + 1 * H, 30.0, 30.0)                  # start of the day: the even rate = 13.2 / 24 h = 0.55 %/h = 1 lane
late_idle = lanes(day3 + 21 * H, 30.0, 30.0)            # 3 h left, nothing used today: unpaced = 13.2 / 3 = 4.4 %/h = 9 lanes (the burst)
assert even == 1, even
assert late_idle <= 2 * even + 1 and late_idle >= even, f"a late hour of an idle day must not burst: {late_idle} lanes (even {even})"

# the pace is a cap on the rate, not a stop: a day that is on its even pace keeps its lanes; a burst day (room used up) still drops to the floor
assert lanes(day3 + 12 * H, 36.6, 30.0) >= 1, "on the even pace: lanes stay"
assert lanes(day3 + 12 * H, 44.0, 30.0) == 1, "ahead of the pace (more than the day's limit used): the floor"

# zero workers stays allowed when the weekly budget requires it: the floor (n_lo) is not raised by the pace
assert lanes(day3 + 21 * H, 30.0, 30.0, n_lo=0) <= late_idle
assert lanes(day3 + 12 * H, 44.0, 30.0, n_lo=0) == 0, "no room left today and a floor of 0: zero workers"

# the last day before the reset is not capped: what is left of the week must be usable (no lost budget)
last = RESET - 3 * H
assert A.status(60.0, RESET, [S(RESET - D, 55.0), S(last - 60, 60.0)], last)["pace_free"] is True
assert lanes(last, 60.0, 55.0, n_hi=40) > late_idle, "the last day: no pace cap"
# the pace cap shows in status (the governor line / tests read it) and is above the even rate
st = A.status(30.0, RESET, [S(day3, 30.0)], day3 + 21 * H)
assert st["pace_free"] is False and abs(st["pace_rate"] - 2 * st["limit"] / 24) < 1e-9, st
print("OK")
