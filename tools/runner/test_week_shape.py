"""#3501 Friday and Saturday get a little more of the week (owner, 10 Dec): the weekly plan weighs those two Israel days a bit more, Sunday to Thursday a bit less,
and the whole week still aims at the same target at the Saturday 17:00 reset. Run: python3 tools/runner/test_week_shape.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-week-shape-"); os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys; sys.argv.append("--dry-run")
from datetime import datetime
from zoneinfo import ZoneInfo
import auto_lanes as A
import runner as r

D, H = 86400, 3600
# the real reset: Saturday 17:00 Israel (2027-01-16); the week starts the Saturday before at 17:00
RESET = datetime(2027, 1, 16, 17, 0, tzinfo=ZoneInfo("Asia/Jerusalem")).timestamp()
START = RESET - 7 * D
BONUS = 0.15
shape = A.shape_fn(BONUS)

# the weight of a stretch of time: a plain day = 1, Friday and Saturday (Israel days) = 1 + bonus; hour by hour
assert A.shape_fn(0) is None and A.shape_fn(-1) is None and A.shape_fn(None) is None, "no bonus = the old even plan"
assert abs(shape(START + 2 * D, START + 3 * D) - 1.0) < 1e-9, "Mon 17:00 -> Tue 17:00: plain"
assert abs(shape(START + 6 * D, START + 7 * D) - (1 + BONUS)) < 1e-9, "Fri 17:00 -> Sat 17:00: Friday evening + Saturday"
assert abs(shape(START, START + D) - (7 * (1 + BONUS) + 17) / 24) < 1e-9, "Sat 17:00 -> Sun 17:00: 7 h of Saturday, 17 h of Sunday"
assert abs(shape(START + 5 * D, START + 6 * D) - (7 + 17 * (1 + BONUS)) / 24) < 1e-9, "Thu 17:00 -> Fri 17:00: 17 h of Friday"

# the plan: every day spends exactly its limit; Friday/Saturday get more, Sunday to Thursday less, and the week ends at the SAME target
TARGET = 99.0
def week(shape_):
    w, lims = 0.0, []
    for k in range(7):
        lim = A.soft_limit(w, RESET, START + k * D, TARGET, shape=shape_)
        lims.append(lim); w += lim
    return w, lims
w0, even = week(None)
w1, shaped = week(shape)
assert abs(w0 - TARGET) < 1e-6 and abs(w1 - TARGET) < 1e-6, (w0, w1)          # the week target is unchanged
assert all(abs(x - TARGET / 7) < 1e-6 for x in even[:5]), even                  # the old plan: even
assert shaped[6] > even[6] + 1.0, (shaped[6], even[6])                          # the Friday evening + Saturday day gets a little more
assert shaped[5] > even[5] and shaped[6] > shaped[5] > shaped[3], shaped      # Friday (day 5 is mostly Friday) more than a plain day
assert max(shaped[1:5]) < even[1] and abs(shaped[2] - shaped[3]) < 1e-6, shaped  # a little less Sunday to Thursday
assert abs(shaped[6] / shaped[2] - (1 + BONUS)) < 0.02, shaped                  # small: about the bonus, not more
assert shaped[6] <= A.BAND_HI, "still inside the daily band"
# a day under its limit catches up: the limit follows what is left, the week still ends at the target (also after a light Sunday)
w, lims = 0.0, []
for k in range(7):
    lim = A.soft_limit(w, RESET, START + k * D, TARGET, shape=shape); used = lim * (0.5 if k == 1 else 1.0); lims.append(lim); w += used
assert lims[6] > lims[2] and abs(w - TARGET) < 1e-6, (lims, w)

# status carries today's relative weight; on a plain day the shaped limit is a bit lower (the points wait for the weekend), on Thursday evening -> Friday it weighs more
mon = START + 2 * D + 6 * H           # Tuesday 00:00 Israel (pace day Mon 17:00 -> Tue 17:00), week at 40 at the day start
hist = [{"at": START + 2 * D - 60, "week": 40.0, "busy": 1}, {"at": mon - H, "week": 40.5, "busy": 1}]
s_even = A.status(41.0, RESET, hist, mon, TARGET)
s_shape = A.status(41.0, RESET, hist, mon, TARGET, shape=shape)
assert abs(s_even["limit"] - 59 / 5) < 1e-9 and abs(s_shape["limit"] - 59 / (3 + (7 + 17 * 1.15) / 24 + 1.15)) < 1e-9 and s_shape["limit"] < s_even["limit"], (s_shape, s_even)
assert abs(s_even.get("weight", 1.0) - 1.0) < 1e-9 and abs(s_shape["weight"] - 1.0) < 1e-9
fri = START + 5 * D + 9 * H           # Friday 02:00 Israel (pace day Thu 17:00 -> Fri 17:00), week at 60 at the day start
hist2 = [{"at": START + 5 * D - 60, "week": 60.0, "busy": 1}, {"at": fri - H, "week": 60.5, "busy": 1}]
sf = A.status(61.0, RESET, hist2, fri, TARGET, shape=shape)
assert abs(sf["weight"] - (7 + 17 * (1 + BONUS)) / 24) < 1e-9 and sf["weight"] > 1.0, sf
# apply() reads it from g["shape"]; no shape = exactly the old result
core = {"lanes": 3, "stop": False, "n_lo": 1, "n_hi": 12, "week_pct": 41.0, "week_reset": RESET, "why": "w"}
G = {"step": 2, "ceiling": 12, "target": TARGET, "reserve": 0}
g0 = A.apply(core, 3, hist, mon, G, prev=None)
g1 = A.apply(core, 3, hist, mon, {**G, "shape": shape}, prev=None)
assert abs(g0["auto"]["limit"] - 59 / 5) < 1e-9 and g1["auto"]["limit"] < g0["auto"]["limit"], (g0["auto"], g1["auto"])
assert A.apply(core, 3, hist, mon, {**G, "shape": None}, prev=None)["auto"]["limit"] == g0["auto"]["limit"]

# the setting is in config: small, and the runner passes it to the plan
cfg = r.CFG.get("week_shape") or {}
assert 0 < float(cfg.get("fri_sat_bonus", 0)) <= 0.25, f"a small bonus in config.toml [week_shape]: {cfg}"
assert r.week_shape() is not None
r.CFG["week_shape"] = {"fri_sat_bonus": 0}; assert r.week_shape() is None, "0 = off"
r.CFG["week_shape"] = cfg
print("week shape ok")
