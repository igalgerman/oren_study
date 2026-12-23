"""#3740: after the weekly reset the lane count falls to the even pace at once; no count is carried over from the old week.
Run: python3 tools/runner/test_week_reset_lanes.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-week-reset-"); os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys
sys.argv.append("--dry-run")
from datetime import datetime as _dt, timezone as _tz
import auto_lanes as A
import runner as r

H, D = 3600, 86400
NOW = 1_800_000_000.0
OLD_RESET = NOW - 2 * H                     # the old week ended 2 h ago
NEW_RESET = OLD_RESET + 7 * D               # the new week's reset
G = {"stale_s": 900}
CEIL = r.GOV["ceiling"]
FLOOR = r.GOV["floor"]
def iso(t): return _dt.fromtimestamp(t, _tz.utc).isoformat()
def ux(week, reset, age=60): return {"five_h_pct": None, "week_pct": week, "week_reset": iso(reset) if reset else None, "at": iso(NOW - age)}

# helper: the new week is seen from the previous decision's reset time (or a reading whose reset jumped a week ahead)
assert r.new_week(OLD_RESET, NEW_RESET, NOW) and r.new_week(OLD_RESET, None, NOW)
assert not r.new_week(NEW_RESET, NEW_RESET, NOW) and not r.new_week(None, NEW_RESET, NOW)
assert r.new_week(NOW + 5 * D, NOW + 12 * D, NOW)                    # the reset time itself moved a week ahead (early reset)

# 1) the old week ended with the ceiling; first reading of the new week: the even-pace count, no step-down from the old count
fresh = ux(1.0, NEW_RESET)
_old = r.governor(fresh, [], NOW, G, prev=CEIL, busy=0, ready=30)                       # no knowledge of the old week: steps from prev
_new = r.governor(fresh, [], NOW, G, prev=CEIL, prev_week_reset=OLD_RESET, busy=0, ready=30)
_even = r.governor(fresh, [], NOW, G, prev=None, busy=0, ready=30)
assert _new["lanes"] == _even["lanes"] and _new["lanes"] < CEIL, (_new["lanes"], _even["lanes"])
assert _old["lanes"] > _new["lanes"], (_old["lanes"], _new["lanes"])                              # without the new-week rule the count only stepped down a little
# and with a count that is above the even pace nothing is held: even pace + one pass later the normal steps apply
_after = r.governor(ux(1.5, NEW_RESET), [], NOW + 600, G, prev=_new["lanes"], prev_week_reset=NEW_RESET, busy=0, ready=30)
assert abs(_after["lanes"] - _new["lanes"]) <= r.GOV["step"], _after

# 2a) a new-week reading without a reset time: at most the floor, never the previous count
g = r.governor(ux(1.0, None), [], NOW, G, prev=CEIL, prev_week_reset=OLD_RESET, busy=0, ready=30)
assert g["lanes"] <= FLOOR and not g["stop"], g
g = r.governor(ux(None, None), [], NOW, G, prev=CEIL, prev_week_reset=OLD_RESET, busy=0, ready=30)
assert g["lanes"] <= FLOOR, g
# 2b) a stale reading after the old reset time: the floor, never the held count (the same prev inside the old week still holds)
_stale = {"five_h_pct": 20, "five_h_reset": iso(NOW + 4 * H), "week_pct": 50, "week_reset": iso(OLD_RESET), "at": iso(NOW - 16 * 60)}
g = r.governor(_stale, [], NOW, G, prev=6, stale_since=NOW, prev_week_reset=OLD_RESET, busy=0, ready=30)
assert g["lanes"] <= FLOOR, g
g = r.governor(None, [], NOW, G, prev=6, stale_since=NOW, prev_week_reset=OLD_RESET)
assert g["lanes"] <= FLOOR, g
g = r.governor(None, [], NOW, G, prev=6, stale_since=NOW, prev_week_reset=NOW + 3 * D)       # inside the week: holds as before (#704)
assert g["lanes"] == 6 and g["why"] == "stale reading: hold", g

# 3) an old-week reading whose reset time has passed never raises the count and never allows more than the floor
_oldweek = ux(96.0, OLD_RESET)
for prev in (None, 0, 1, 4, CEIL):
    for pw in (None, OLD_RESET):
        g = r.governor(_oldweek, [], NOW, G, prev=prev, prev_week_reset=pw, busy=2, ready=30)
        assert g["lanes"] <= FLOOR and (prev is None or g["lanes"] <= prev), (prev, pw, g)
g = r.governor(_oldweek, [], NOW, G, prev=0, busy=0, ready=30); assert g["lanes"] == 0, g        # never raised from 0

# 4) day start of the first day of a week: only samples of the new week (the old week's last sample is no day start)
def S(at, week, busy=0): return {"at": at, "week": week, "busy": busy, "stages": 0}
WS = NEW_RESET - 7 * D                                              # new week start
_now4 = WS + 5 * H
_h = [S(WS - 600, 96.0), S(WS + 10 * 60, 0.5), S(WS + 4 * H, 3.0)]
assert A.week_at_day_start(_h, WS, 3.0, _now4, week_start=WS) == 0.5
st = A.status(3.0, NEW_RESET, _h, _now4)
assert st["w0"] == 0.5 and abs(st["used"] - 2.5) < 1e-9, st                                      # day one counts against the daily limit
assert st["limit"] < 99 / 7 + 1e-9 and st["room"] < st["limit"], st
# old week sample only (no sample of the new week yet): never the old week's value
assert A.status(0.0, NEW_RESET, [S(WS - 600, 96.0)], WS + H)["w0"] == 0.0
# a late old-week reading just after the reset (higher than the current reading) is not a day start
assert A.status(2.0, NEW_RESET, [S(WS + 5 * 60, 96.0)], WS + H)["w0"] == 2.0
# later days still take the last sample at or before their start, inside the week
_h2 = [S(WS - 600, 96.0), S(WS + 10 * 60, 0.5), S(WS + D - 60, 14.0)]
assert A.status(20.0, NEW_RESET, _h2, WS + D + 3 * H)["w0"] == 14.0

# 5) a worker that started before the reset and still runs counts as busy; its use is in the new week's first day
g0 = r.governor(fresh, [], NOW, G, prev=CEIL, prev_week_reset=OLD_RESET, busy=0, ready=30)
g3 = r.governor(fresh, [], NOW, G, prev=CEIL, prev_week_reset=OLD_RESET, busy=3, ready=30)
assert g3["need"] < g0["need"] and g3["n_hi"] >= 3, (g0["need"], g3["need"], g3["n_hi"])           # the three running workers are counted as busy in the first pass of the new week
_hb = [S(WS + 10 * 60, 0.0, busy=3), S(WS + 3 * H, 2.0, busy=3)]
stb = A.status(2.0, NEW_RESET, _hb, WS + 3 * H + 60)
assert abs(stb["used"] - 2.0) < 1e-9, stb

# the automatic count does not step from the old count either: apply() with no prev gives the plan for the day
core = lambda week, **kw: {"lanes": 3, "stop": False, "n_lo": 1, "n_hi": 12, "week_pct": week, "week_reset": NEW_RESET, "why": "w", **kw}
_ap = {"step": 2, "ceiling": 12, "target": 99, "rates": {"base_h": 0.2, "cost": 0.1, "source": "measured"}}
_a = A.apply(core(0.5), 3, _h, WS + 4 * H, _ap, prev=None)
_b = A.apply(core(0.5), 3, _h, WS + 4 * H, _ap, prev=12)
assert _a["lanes"] <= _b["lanes"] and _b["lanes"] >= 10, (_a["lanes"], _b["lanes"])               # the old stepping kept 10+ lanes; with no prev the plan decides
print("ok #3740 weekly reset: the lane count falls to the even pace at once")

# 6) #5529: a usage reset INSIDE the week (same week_reset, 67 -> 0): the daily band is lifted, the rest is spread evenly to the window end
import usage_alarms as U, gov_agent as GA, gov_route
RESET5 = NEW_RESET
T = RESET5 - int(2.8 * D)                                           # the reset happens 2.8 days before the window end
_pre = [S(T - 3 * H, 66.0), S(T - 2 * H, 66.5), S(T - H, 67.0)]
_cfg = {"step": 2, "ceiling": 18, "target": 99, "reserve": 0, "day_max": 18.0, "rates": {"base_h": 0.2, "cost": 0.1, "source": "measured"}}
_core = lambda week: {"lanes": 3, "stop": False, "n_lo": 1, "n_hi": 18, "week_pct": week, "week_reset": RESET5, "why": "w"}
def _passes(week, hist, now, prev, n=12):
    g = None
    for i in range(n):
        g = A.apply(_core(week), 3, hist, now + i * 60, _cfg, prev=prev); prev = g["lanes"]
    return g
assert A.reset_since(_pre, RESET5 - 7 * D, T, 67.0) is None and A.reset_since(_pre, RESET5 - 7 * D, T, 58.0) is None     # no drop / 9 points: no reset
assert A.reset_since(_pre, RESET5 - 7 * D, T, 57.0) == T                                                                 # 10 points
_g = _passes(0.0, _pre + [S(T, 0.0)], T, prev=3)
assert _g["lanes"] > 6, _g
assert _g["auto"]["limit"] > 18.0 or _g["auto"]["room"] / _g["auto"]["hours_left"] >= 1.4, _g          # not the 18 %/day band: 99 % over 67 h is 1.47 %/h
assert _g["lanes"] == 13 and _g["auto"]["need_lanes"] == 13 and "reset" in _g["why"], _g                # (99/67.2 - 0.2) / 0.1
# the same place in the week without a drop keeps the band
_n = _passes(0.0, [S(T - H, 0.0), S(T, 0.0)], T, prev=3)
assert _n["auto"]["limit"] <= 18.0 and "reset" not in _n["why"], _n
# lanes fall as usage rises, to the floor at the target
_hist = _pre + [S(T, 0.0)]; _seen = []
for week, at in ((0.0, T), (50.0, T + D), (80.0, T + D + 12 * H), (99.0, T + 2 * D)):
    _hist = _hist + [S(at, week)]; _seen.append(_passes(week, _hist, at, prev=_seen[-1] if _seen else 3)["lanes"])
assert _seen[0] > 6 and _seen == sorted(_seen, reverse=True) and _seen[-1] == 1, _seen
assert A.reset_since(_hist, RESET5 - 7 * D, T + 2 * D, 99.0) == T                                       # the reset is still known after usage passed the old value
# one bad reading (67 -> 0 -> 67) is no reset; the normal weekly reset (old reading just after it) is none either
assert A.reset_since(_pre + [S(T, 0.0), S(T + 600, 67.0)], RESET5 - 7 * D, T + 700, 67.0) is None
assert A.reset_since([S(WS + 5 * 60, 96.0)], WS, WS + 2 * H, 2.0) is None

# the alarm: lanes needed above lanes allowed for 30 min with ready work (also at 0 lanes)
def _ev(allowed, st, now, ready=5, **kw):
    gv = {**_g, "lanes": allowed, **kw}
    return U.evaluate(gv, allowed, [], now, st, live=(ready, allowed, allowed))
for allowed in (0, 3):
    f, st = _ev(allowed, {}, T); assert "LANES-SHORT" not in [x[0] for x in f]
    f, st = _ev(allowed, st, T + 29 * 60); assert "LANES-SHORT" not in [x[0] for x in f]
    f, st = _ev(allowed, st, T + 31 * 60); t = dict((r, x) for r, x, _ in f)["LANES-SHORT"]; assert "13" in t and f"{allowed} " in t, t
    f, st = _ev(13, st, T + 32 * 60); assert "LANES-SHORT" not in [x[0] for x in f] and "short_since" not in st      # enough lanes: the clock resets
assert "short_since" not in _ev(3, {}, T, ready=0)[1]                                                  # nothing ready: no alarm
assert "short_since" not in _ev(3, {}, T, stop=True)[1]                                                # a stop holds them on purpose
assert "short_since" not in _ev(0, {}, T, budget_zero={"until": T + H})[1]
assert gov_route.is_governor_kind("LANES-SHORT")                                                       # the governor handles it; never the owner

# GOV-WORKERS-OFF fires well before 24 h in the last 3 days of a window
c = GA.settings({})
assert GA.off_alarm({"off_since": T - 4 * H}, T, c, T + 2 * D), "4 h off in the last 3 days"
assert GA.off_alarm({"off_since": T - 2 * H}, T, c, T + 2 * D) == ""
assert GA.off_alarm({"off_since": T - 4 * H}, T, c, T + 4 * D) == ""                                    # earlier in the week: a day, as before
assert GA.off_alarm({"off_since": T - 9 * H, "off_alarmed": T - 5 * H}, T, c, T + 2 * D) == ""          # not repeated within a day

# the owner reserve is not changed
assert r.GOV["reserve"] == float(r.CFG.get("governor_reserve", 5)) and r.GOV["release_h"] == float(r.CFG.get("governor_reserve_release_h", 12))
print("ok #5529 usage reset inside the week: spread to the deadline, alarms")
