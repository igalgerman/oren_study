"""#2412 v1: automatic week-only lanes with a soft daily limit (16-18 % of the week). Run: python3 tools/runner/test_auto_lanes.py
Synthetic weeks: even days stay inside the band, a burst day is slowed (never stopped), an under day catches up inside the band, the override of 8 is ignored."""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-auto-lanes-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys, json; sys.argv.append("--dry-run")
import auto_lanes as A
import runner as r; r.FACTORY_MAX = 100   # #3766: not about the factory cap

H, D = 3600, 86400
RESET = 1_800_000_000
START = RESET - 7 * D
def S(at, week, busy=0): return {"at": at, "week": week, "busy": busy, "stages": 0}
def core(week, now, **kw): return {"lanes": 3, "stop": False, "n_lo": 1, "n_hi": 12, "week_pct": week, "week_reset": RESET, "why": "w", **kw}
G = {"step": 2, "ceiling": 12, "target": 99}

# soft limit: what is left over the days left; never above the band's top, and no minimum any more (#2875)
assert abs(A.soft_limit(0, RESET, START) - 99 / 7) < 1e-9          # 99/7 = 14.1: below the old 16 floor
assert A.soft_limit(95, RESET, START + 6 * D) == 4.0              # the last day: only what is left to the target
assert abs(A.soft_limit(50, RESET, START + 4 * D) - 16.33) < 0.01  # 49 left over 3 days
assert A.soft_limit(10, RESET, START + 4 * D) == 18.0             # far behind: capped at 18, never more
assert A.soft_limit(90, RESET, START + 4 * D) == 3.0              # the week cannot afford 16 a day: 9 left over 3 days
assert abs(A.soft_limit(70, RESET, START + 4 * D) - 29 / 3) < 1e-9
# ... and it rises again when the days run lighter than planned
assert A.soft_limit(72, RESET, START + 5 * D) > A.soft_limit(70, RESET, START + 4 * D)
# the last 48 h: no upper band, what is left is spread evenly (nothing lost, no burst)
assert A.soft_limit(40, RESET, START + 5 * D) == 29.5 and A.soft_limit(40, RESET, START + 6 * D) == 59.0
assert A.soft_limit(40, RESET, START + 4 * D) == 18.0 and A.soft_limit(0, RESET, START, day_max=10) == 10.0
# measured rates give the lanes of the day: room 12 %/day -> 0.5 %/h, base 0.2, 0.1 per lane -> 3 lanes
_n = START + 2 * D; _r = {"base_h": 0.2, "cost": 0.1, "source": "measured"}
_g = A.apply(core(39.0, _n), 3, [S(_n, 39.0)], _n, {**G, "target": 99.0, "rates": _r}, prev=None)
assert _g["lanes"] == 3 and "measured, base 0.20" in _g["why"], _g
# status
now = START + 2 * D + 6 * H; hist = [S(START + 2 * D - 60, 30.0), S(now - H, 33.0)]
st = A.status(34.0, RESET, hist, now); assert st["w0"] == 30.0 and abs(st["used"] - 4.0) < 1e-9 and abs(st["limit"] - 69 / 5) < 1e-9 and st["room"] > 0, st
assert A.status(None, RESET, hist, now) is None and A.status(34.0, now - 1, hist, now) is None
# a burst day: used above the limit -> the floor, not 0, not a stop
g = A.apply(core(30 + 19, now), 3, [S(START + 2 * D - 60, 30.0)], now, G, prev=6)
assert g["lanes"] == 1 and g["rule"] == "auto lanes" and not g["stop"] and g["auto"]["room"] < 0, g
# room left: lanes by room / hours / cost, at most `step` from the previous count
g = A.apply(core(31, now), 3, [S(START + 2 * D - 60, 30.0)], now, G, prev=2)
assert 1 <= g["lanes"] <= 4 and "soft limit" in g["why"], g
# a stop is never lifted, no reading = the core's count
_s = A.apply(core(31, now, stop=True), 0, hist, now, G); assert _s["stop"] and _s["lanes"] == 0, _s
assert A.apply({**core(31, now), "week_pct": None}, 3, hist, now, G)["lanes"] == 3
# #2571: day start 96% with target 99 - reserve 3: the soft limit is never 0.0 and the floor lane runs
assert A.soft_limit(96, RESET, START + 2 * D, 96.0) >= A.MIN_LIMIT > 0
_h96 = [S(START + 2 * D - 60, 96.0)]
g = A.apply(core(96.0, now), 3, _h96, now, {**G, "target": 96.0}, prev=1)
assert g["auto"]["limit"] > 0 and g["lanes"] == 1 and not g["stop"], g
# the start path: a used-up day (room <= 0) gives 1 lane and select() starts exactly one ready issue with it
_g = A.apply(core(96.0, now), 3, _h96, now, {**G, "target": 96.0}, prev=1)
_ready = [{"number": n, "labels": ["ready-for-agent", "infra", "P2"], "createdAt": f"2026-01-{n:02d}"} for n in (1, 2, 3)]
assert _g["auto"]["room"] <= 1.0 and len(r.select(_ready, _g["lanes"], 5)) == 1, _g
_b = A.apply(core(30 + 19, now), 3, [S(START + 2 * D - 60, 30.0)], now, G, prev=6)
assert _b["auto"]["room"] < 0 and _b["lanes"] == 1 and len(r.select(_ready, _b["lanes"], 5)) == 1, _b
# the day boundary: the first day of the week has day start = week start
st0 = A.status(2.0, RESET, [], START + 5 * H, 99); assert st0["w0"] == 2.0

# one simulated week, hourly, true cost 0.25 %/h per busy lane, control 0.1 %/h; work always ready
def week(burst_day=None, burst=0.0, hours=168):
    w, hist, prev, days = 0.0, [], 3, [0.0] * 7
    for k in range(hours):
        t = START + k * H
        hist.append(S(t, round(w, 1), prev))
        g = A.apply(core(round(w, 1), t), 3, hist[-72:], t, G, prev=prev)
        n = g["lanes"]; prev = n
        add = 0.1 + 0.25 * n + (burst if burst_day == k // 24 and k % 24 == 2 else 0.0)
        w += add; days[k // 24] += add
    return w, days
w, days = week()
assert all(d <= 18.6 for d in days[:6]), days                                  # even days stay inside the band (one pass of slack)
assert min(days) >= 10.0 and max(days) <= 18.6 and 93 <= w <= 99.5, (w, days)  # #2875: an even week up to the target: no day starved at the end, no burst before the reset
wb, db = week(burst_day=2, burst=15.0)
assert db[2] < 15.0 + 18.0 + 4 and max(db[3:6]) <= 18.6, db                    # the burst day is slowed (lanes at the floor), later days stay inside the band
assert db[2] - 15.0 <= 18.6, db
# runner: the override of 8 is ignored, the governor line shows today's soft limit and use
for f in ("usage.json", "usage_hist.jsonl", "governor.json"): (r.RUNS / f).unlink(missing_ok=True)
import time
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
(r.RUNS / "usage.json").write_text(json.dumps({"five_h_pct": None, "week_pct": 31.0, "at": iso(now - 30), "week_reset": iso(RESET)}))
(r.RUNS / "usage_hist.jsonl").write_text("".join(json.dumps(x) + "\n" for x in hist), encoding="utf-8")
(r.RUNS / "override.json").write_text(json.dumps(r.override_make("8", now)))
gv = r.governor_pass(2, now=now, ready=20, models={"sonnet": 2})
assert gv["rule"] == "auto lanes" and gv["lanes"] < 8 and "override" not in gv, gv
assert "soft limit" in r.governor_text(gv) and "auto lanes" in r.decision_line(gv, 2), (r.governor_text(gv), r.decision_line(gv, 2))

# ---- #2437 v2 ----
# (1) ONE burn definition: the governor's cost and usage_report's per-busy-agent-hour number come from the same function on the same week
import usage_report as UR
wk_now = START + 3 * D
wk = [S(START + k * H, round(0.1 * k + 0.2 * k * (1 if k % 2 else 0.5), 2), 2 if k % 3 else 0) for k in range(72)]
span = wk_now - START
gov_cost = A.lane_cost.measure(wk, wk_now, span)["cost"]
assert gov_cost is not None
assert A.lane_cost.burn_per_agent_h(wk, wk_now, span) == gov_cost and UR.burn_per_agent_h(wk, wk_now, span) == gov_cost, gov_cost
# a week with idle gaps and stage runs: the report line number is that same cost (one definition), not points over busy hours of every pair
assert UR.measures(wk, [], wk_now + 10, wk_now + 1)["pts_per_busy_h"] == UR.burn_per_agent_h(wk, wk_now + 10, 86400)
# (2) the end-of-week reserve: config key auto_week_reserve with a default; target = goal - reserve; lanes shrink as it is approached
assert A.RESERVE_DEFAULT == 3.0 and A.target_of({"target": 99}) == 96.0 and A.target_of({"target": 99, "reserve": 10}) == 89.0
t = START + 5 * D + 2 * H; h5 = [S(START + 5 * D - 60, 80.0)]
def lanes_at(week, reserve):
    return A.apply(core(week, t, n_hi=12), 3, h5, t, {**G, "reserve": reserve}, prev=None)["lanes"]
seq = [lanes_at(w, 3) for w in (80.5, 84.0, 88.0, 92.0, 96.0)]
assert seq == sorted(seq, reverse=True) and seq[-1] == 1 and seq[0] > seq[-1], seq      # the closer to the reserve, the fewer lanes; at it, the floor
assert lanes_at(88.0, 10) <= lanes_at(88.0, 0), (lanes_at(88.0, 10), lanes_at(88.0, 0))
g = A.apply(core(88.0, t), 3, h5, t, {**G, "reserve": 3}, prev=None)
assert g["auto"]["reserve"] == 3 and "reserve 3%" in g["why"] and "burn" in g["why"], g["why"]
# (3) startup.py: one plain line with burn, reserve, lanes, reason
import startup, tempfile, pathlib
rd = pathlib.Path(tempfile.mkdtemp()); (rd / "governor.json").write_text(json.dumps(g))
line = [l for l in startup.live_state(cache={}, gh=lambda *a: (1, ""), runs=rd).split("\n") if l.startswith("governor")][0]
assert "burn" in line and "reserve 3%" in line and "lanes" in line and "\n" not in line and "auto lanes" in line, line
# #2875: in the last 48 h there is no daily cap (use what is left); before that at most 18
assert A.soft_limit(40.0, 47 * 3600, 0) > 18 and A.soft_limit(40.0, 24 * 3600, 0) == A.TARGET - 40.0
assert A.soft_limit(10.0, 73 * 3600, 0) == A.BAND_HI
# #2995: the decision carries the ONE week target the lanes use (goal - reserve), and the governor tick logs that, not the core plan's 94
_p = A.apply(core(88.0, t), 3, h5, t, {**G, "target": 100.0, "reserve": 0}, prev=None)
assert _p["plan_target"] == 100.0 and _p["plan_reserve"] == 0.0, _p
import governor as _G
_tk = _G.entry({**_p, "c": 94.0, "reserve": 5.0}, t, {"types": {}})
assert _tk["target_pct"] == 100.0 and _tk["reserve_pct"] == 0.0, _tk
assert _G.entry({"lanes": 2, "c": 94.0, "reserve": 5.0}, t, {"types": {}})["target_pct"] == 94.0     # no auto plan: the core figure
# #2995 review: the need follows the same target; the formula's "minus X for base burn and the tail" is only base burn + tail, not the 94/100 gap
_c = {"lanes": 3, "stop": False, "n_hi": 6, "n_lo": 1, "c": 94.0, "reserve": 5.0, "need": 0.5, "hours": 48, "week_pct": 70, "week_reset": t + 48 * 3600, "b": 0.3, "b0": 0.1}
_q = A.apply(_c, 3, h5, t, {**G, "target": 100.0, "reserve": 0}, prev=None)
assert _q.get("plan_need") is not None and abs(_q["plan_need"] - (0.5 + 6 / 48)) < 1e-9, _q.get("plan_need")
_e = _G.entry(_q, t, {"types": {}}); assert abs(_e["need_pct_h"] - _q["plan_need"]) < 1e-9, _e
_f = _G.need_formula({**_e, "week_pct": 70, "hours_left": 48})
assert "(100 - 70) / 48 h = 0.62%/h in all, minus 0.00 for base burn" in _f, _f      # need 0.625 = all 0.625: no hidden gap
print("ok #2412 auto lanes: band, burst day slowed, catch-up, override ignored")
