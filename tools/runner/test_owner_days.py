"""#2875 the owner's busy days: history per weekday, the margin the lane plan keeps free, its release hour by hour; and the credit cap going back
to normal at the renewal. python3 tools/runner/test_owner_days.py"""
import json, os, tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

os.environ["OREN_TEST"] = "1"
RUNS = Path(tempfile.mkdtemp()); os.environ["RUNNER_RUNS"] = str(RUNS)
import owner_days as O
import auto_lanes as A
import forecast as F

H = 3600
at = lambda *a: datetime(*a, tzinfo=timezone.utc).timestamp()
FRI = at(2026, 12, 10, 22)              # Friday 00:00 in Israel (UTC+2)
RESET = at(2026, 12, 12, 15)            # the week ends Saturday 17:00 Israel

# no history yet: the config margin for Friday and Saturday, nothing else
assert O.extras({}, {}) == {4: 6.0, 5: 6.0}
assert O.extras({}, {"owner_margin": {"enabled": False}}) == {}
assert O.extras({}, {"owner_margin": {"fri": 9, "sat": 0}}) == {4: 9.0}
assert abs(O.ahead({4: 6.0}, FRI, FRI + 24 * H) - 6.0) < 1e-9 and abs(O.ahead({4: 6.0}, FRI + 12 * H, FRI + 48 * H) - 3.0) < 1e-9
assert abs(O.ahead({4: 6.0, 5: 6.0}, FRI, RESET) - (6 + 6 * 17 / 24)) < 1e-9 and O.ahead({}, FRI, RESET) == 0

# history is recorded only from a calibrated split; a day written early does not count as a full day
assert O.record({"calibrated": False, "owner_pc": 3, "unexplained": 1}, FRI, RUNS) is False and O.load(RUNS) == {}
assert O.record({"calibrated": True, "owner_pc": 3.0, "unexplained": 1.5}, FRI + 23 * H, RUNS)
assert O.load(RUNS) == {"2026-12-11": {"pts": 4.5, "hour": 23}}, O.load(RUNS)
assert O._full({"2026-12-11": {"pts": 4, "hour": 9}}) == []

def history(fri, sat, normal=2.0, weeks=3):
    out = {}
    d = date(2026, 11, 15)
    for k in range(7 * weeks):
        day = d + timedelta(days=k); w = day.weekday()
        out[day.isoformat()] = {"pts": fri[k // 7] if w == 4 else sat[k // 7] if w == 5 else normal, "hour": 23}
    return out

e = O.extras(history([8, 14, 10], [2, 2, 2]), {})
assert abs(e[4] - 8.4 * O.SAFETY) < 1e-9, e           # #3616: newest weeks weigh more: the Friday 1 week older (14 - 2 = 12) counts x0.7 = 8.4, above the newest (10 - 2 = 8)
assert 5 not in e, e         # #4635: a quiet Saturday history holds nothing: no configured floor any more
assert set(e) == {4}, e
assert O.extras(history([90, 90, 90], [2, 2, 2]), {})[4] == O.MAX_EXTRA
mon = {k: ({**v, "pts": 9.0} if date.fromisoformat(k).weekday() == 0 else v) for k, v in history([2, 2, 2], [2, 2, 2]).items()}
assert O.extras(mon, {})[0] == 7.0 * O.SAFETY         # history also finds a busy day that was not configured
ln = O.line(history([8, 14, 10], [2, 2, 2]), {})
assert "fri 12.6 (3 days, newest 04 Dec)" in ln and "sat" not in ln and "21 recorded days" in ln, ln      # #3616: per weekday, the days it came from

# #3616: four old heavy days plus three recent light weeks: the margin follows the recent weeks, an old heavy day stops dominating after it ages out
def week_hist(heavy, light, heavy_weeks):
    """Fridays 0..11 weeks back (0 = newest, 4 Dec); the Fridays in heavy_weeks hold `heavy` points, the others `light`; every other day is a normal 2.0."""
    out, d0 = {}, date(2026, 12, 4)
    for k in range(12):
        fri = d0 - timedelta(days=7 * k)
        for j in range(-4, 3):
            day = fri + timedelta(days=j)
            if day <= date(2026, 12, 5): out[day.isoformat()] = {"pts": 2.0, "hour": 23}
        out[fri.isoformat()] = {"pts": heavy if k in heavy_weeks else light, "hour": 23}
    return out
off = {"owner_margin": {"fri": 0, "sat": 0}}               # no configured floor: the history alone decides
old = week_hist(30.0, 3.0, heavy_weeks=(7, 8, 9, 10))     # four heavy Fridays 7-10 weeks old, the newest weeks light (3 = 1 above a normal day)
assert abs(O.extras(old, off)[4] - 1.0 * O.SAFETY) < 1e-9, O.extras(old, off)                    # = the recent maximum above a normal day, not the old 28
aging = week_hist(30.0, 3.0, heavy_weeks=(3,))            # inside the window it still counts, damped by age: 28 x 0.7^3
assert abs(O.extras(aging, off)[4] - 28 * 0.7 ** 3 * O.SAFETY) < 1e-9, O.extras(aging, off)
assert O.extras(week_hist(30.0, 3.0, heavy_weeks=(0,)), off)[4] == O.MAX_EXTRA, "a heavy NEW Friday still counts in full (28, capped)"
assert O.extras(week_hist(30.0, 3.0, heavy_weeks=(7, 8, 9, 10)), {})[4] == 1.0 * O.SAFETY, "#4635: no configured floor: the recent history times the safety factor"
assert "fri 6.0 (config)" in O.line({}, {}), "no history: the config value, never a day count"
one = {k: v for k, v in history([8, 14, 10], [2, 2, 2]).items() if date.fromisoformat(k).weekday() not in (4,) or k == "2026-12-04"}
assert "fri 6.0 (config)" in O.line(one, {}) and "1 day" not in O.line(one, {}), O.line(one, {})      # one recorded Friday does not decide: labelled config
assert O.WINDOW_WEEKS == 6 and abs(O.WEIGHT - 0.7) < 1e-9

# #4635: replay 10 recorded days of real owner use (0.3 to 0.8 points a day): the keep for Fri and Sat follows it (within 2x of the max), not the config 6.0 / floor 3.0
rec = [0.5, 0.3, 0.8, 0.4, 0.6, 0.7, 0.3, 0.5, 0.6, 0.8]       # Tue 1 Dec .. Thu 10 Dec (Fri 4 / Sat 5 hold 0.6 / 0.7)
replay = {(date(2026, 12, 1) + timedelta(days=i)).isoformat(): {"pts": v, "hour": 23} for i, v in enumerate(rec)}
rk = O.extras(replay, {})
assert rk and all(x <= 2 * max(rec) for x in rk.values()), rk
assert O.extras(replay, {})[4] <= 1.6 and O.extras(replay, {})[5] <= 1.6, rk

# #4949: every weekday counts: a Sunday spike (1.4 against a normal 0.3) keeps points for the next Sunday, also when it is the only recorded Sunday or its
# last reading was before 18:00 (the PC went off), and a quiet weekday still keeps nothing
def sunday(first, hour, pts=1.4, last=date(2026, 12, 22)):
    out = {(first + timedelta(days=k)).isoformat(): {"pts": 0.3, "hour": 23} for k in range((last - first).days + 1)}
    out["2026-12-20"] = {"pts": pts, "hour": hour}
    return out
SUN = at(2026, 12, 26, 22)              # the next Sunday, 27 Dec 00:00 in Israel
def next_sunday(days):
    (RUNS / O.NAME).write_text(json.dumps(days), encoding="utf-8")
    try: return O.margin_fn({}, RUNS, at(2026, 12, 22, 10))(SUN, SUN + 24 * H)
    finally: (RUNS / O.NAME).unlink()
for first in (date(2026, 12, 1), date(2026, 12, 14)):          # three recorded Sundays, then only this one
    for hour in (23, 13):
        assert abs(next_sunday(sunday(first, hour)) - 1.65) < 1e-6, (first, hour, next_sunday(sunday(first, hour)))      # (1.4 - 0.3) x 1.5
    assert next_sunday(sunday(first, 23, 0.3)) == 0 and next_sunday(sunday(first, 13, 0.1)) == 0
assert next_sunday(sunday(date(2026, 12, 1), 9)) == 0          # a morning reading is mostly the day before: it does not count
assert 6 not in O.extras(sunday(date(2026, 12, 1), 13, last=date(2026, 12, 20)), {})      # the day is still running: live() handles it, not the history
assert "sun 1.6 (1 day, newest 20 Dec)" in O.line(sunday(date(2026, 12, 14), 13), {}), O.line(sunday(date(2026, 12, 14), 13), {})

# ONLINE: from noon today's own use raises today's margin above what the history expected; before noon it does not
days = history([8, 8, 8], [2, 2, 2]); days["2026-12-11"] = {"pts": 14.0, "hour": 13}
noon, early = FRI + 13 * H, FRI + 9 * H
assert O.live(days, {}, noon) == ("2026-12-11", 12.0) and O.live(days, {}, early) is None and O.live({}, {}, noon) is None
(RUNS / O.NAME).write_text(json.dumps(days), encoding="utf-8")
usual = O.margin_fn({}, RUNS)(noon, FRI + 24 * H); now_more = O.margin_fn({}, RUNS, noon)(noon, FRI + 24 * H)
assert now_more > usual, (usual, now_more)
assert abs(O.margin_fn({}, RUNS, noon, 2.0)(noon, FRI + 24 * H) - 2 * now_more) < 1e-9            # the governor's factor
assert O.ahead({}, FRI + 30 * H, FRI + 40 * H, ("2026-12-11", 12.0)) == 0                          # only that date
assert "fri 11: 14.0 (part)" in O.history_line(days)
import gov_rules
assert gov_rules.PARAMS["margin_scale"][:2] == (0.5, 2.0)
(RUNS / O.NAME).unlink()

# the lane plan keeps it free: earlier in the week the factory does not eat the margin ...
margin = lambda a, b: O.ahead({4: 6.0, 5: 6.0}, a, b)
wed = at(2026, 12, 9, 16)
plain = A.status(60.0, RESET, [], wed, 100.0)
kept = A.status(60.0, RESET, [], wed, 100.0, margin=margin)
assert kept["limit"] < plain["limit"] and kept["room"] < plain["room"], (plain, kept)
total = O.ahead({4: 6.0, 5: 6.0}, A.pace.day_bounds(RESET, wed)[0], RESET)
days = (RESET - A.pace.day_bounds(RESET, wed)[0]) / 86400
assert abs(kept["limit"] - (100 - 60 - total) / days) < 1e-6, (kept, total, days)
# ... on the busy day today's limit holds the owner's points apart from the factory's room, and releases them as the hours pass
morning = A.status(80.0, RESET, [{"at": FRI - 8 * H, "week": 80.0}], FRI + 8 * H, 100.0, margin=margin)
evening = A.status(80.0, RESET, [{"at": FRI - 8 * H, "week": 80.0}], FRI + 16 * H, 100.0, margin=margin)
assert morning["kept"] > evening["kept"] >= 0 and morning["room"] < evening["room"], (morning, evening)
assert abs(morning["room"] - (morning["limit"] - morning["used"] - morning["kept"])) < 1e-9
# no margin = the old numbers
assert A.soft_limit(40.0, RESET, wed) == A.soft_limit(40.0, RESET, wed, kept=0.0, kept_today=0.0) and plain["kept"] == 0

# the one forecast counts them: they will be burned, and they are not the lanes' budget
r = {"base_h": 0.2, "cost": 0.1, "busy": 2.0, "source": "measured"}
v0 = F.view(60.0, RESET, wed, r, 100.0); v = F.view(60.0, RESET, wed, r, 100.0, 10.0)
assert abs(v["recent"] - v0["recent"] - 10) < 1e-9 and v["budget_h"] < v0["budget_h"] and "10.0% still kept for your busy days" in F.line(v), F.line(v)

# the runner and the governor page read the same history
import runner as R
assert R.owner_margin(FRI)(FRI, FRI + 24 * H) > 0
import gov_agent as G
(RUNS / "governor.json").write_text(json.dumps({"week_pct": 60, "week_reset": RESET, "lanes": 2}), encoding="utf-8")
s = G.snapshot(RUNS, {}, wed)
assert "fri 6.0 (config), sat 6.0 (config)" in s["busy_days"] and "OWNER'S BUSY DAYS" in G.brief(s, "test", [])

# 100 % COMES FIRST. Not using it (afternoon, the meter explains by the factory alone) -> most of today's margin is released
rates = {"base_h": 0.3, "cost": 0.1, "busy": 2.0, "by_cause": {"other": 0.1}, "source": "measured"}
now = FRI + 16 * H
quiet = [{"at": now - 4 * H + k * H, "week": 80 + k * 0.4, "busy": 2} for k in range(5)]          # 1.6 points: the factory alone explains it
using = [{"at": now - 4 * H + k * H, "week": 80 + k * 1.0, "busy": 2} for k in range(5)]          # 4 points: someone else is working
assert O.idle(quiet, rates, now) and not O.idle(using, rates, now) and not O.idle(quiet, rates, FRI + 9 * H) and not O.idle(quiet, None, now)
# #6592: unrecorded use (`unknown`) is not factory use either, else it hides that someone else is working
unrec = {**rates, "base_h": 0.5, "by_cause": {"other": 0.1, "unknown": 0.2}}
some = [{"at": now - 4 * H + k * H, "week": 80 + k * 0.75, "busy": 2} for k in range(5)]        # 3 points: 1.4 more than the factory explains
assert not O.idle(some, unrec, now) and O.idle(quiet, unrec, now)
if (RUNS / O.NAME).exists(): (RUNS / O.NAME).unlink()
lanes8 = [{"at": now - 10 * H, "week": 76, "busy": 8}]                              # the factory ran 8 lanes today: it can still burn the margin
assert O.plan({}, RUNS, now, lanes8 + quiet, rates, RESET)(now, RESET) < O.plan({}, RUNS, now, lanes8 + using, rates, RESET)(now, RESET)
# never held longer than the factory could still burn it: full far from the reset, shrinking near it, nothing in the last 3 h
full = lambda t: O.margin_fn({}, RUNS)(t, RESET)
held = lambda t: O.plan({}, RUNS, t, using, rates, RESET)(t, RESET)
assert abs(held(wed) - full(wed)) < 1e-9, (held(wed), full(wed))
late = RESET - 5 * H
assert 0 < held(late) < full(late) and abs(held(late) - O.holdable(using, rates, late, RESET)) < 1e-9, (held(late), full(late))
assert held(RESET - 3 * H) == 0 and held(RESET - 1 * H) == 0

# the last hours before the reset: no reserve, no stop below 100; before them nothing changes
g = {**R.GOV, "end_free_h": 3, "week_stop": 97}
t0 = RESET - 10 * H
gate = lambda w, t: R.week_gate({"week_pct": w, "week_reset": RESET, "now": t, "c": 95, "stop": False, "why": "w"}, g)
assert gate(99, t0)["limit_hit"] and gate(96, t0)["stop"]
late = RESET - 2 * H
assert not gate(99, late)["stop"] and gate(99, late)["end_free"] and gate(100, late)["limit_hit"]
assert R.stop_filter([{"labels": []}], gate(99, late)) and R.stop_filter([{"labels": []}], gate(100, late)) == []
assert not R.end_free({**g, "end_free_h": 0}, RESET, late) and not R.end_free(g, RESET, RESET + H)
iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat()
usage = lambda w, t: {"at": iso(t), "buckets": [{"kind": "seven_day", "pct": w, "reset": iso(RESET)}]}
assert not R.governor(usage(98, late), [], late, g, ready=9)["stop"] and R.governor(usage(98, t0), [], t0, g, ready=9)["stop"]
assert R.GOV["end_free_h"] == 3

# the fast credit spend ends by itself at the renewal
import credit_cap as C
cfg = {"credit_cap": {"daily_mult": 4.0, "pace_to_expiry": False, "plan_first": False},
       "credit_cap_normal": {"from": "2026-12-29", "daily_mult": 1.5, "pace_to_expiry": True, "plan_first": True}}
assert C.settings(cfg, date(2026, 12, 28))["daily_mult"] == 4.0
after = C.settings(cfg, date(2026, 12, 29))
assert after["daily_mult"] == 1.5 and after["pace_to_expiry"] is True and after["plan_first"] is True and "from" not in after, after
import localcfg
real = localcfg.load(Path(__file__).resolve().parent)
assert C.settings(real, date(2026, 12, 29))["daily_mult"] == 1.5 and real["owner_margin"]["fri"] > 0
assert real["auto_week_goal"] == 100 and real["auto_week_reserve"] == 0
print("test_owner_days: ok")
