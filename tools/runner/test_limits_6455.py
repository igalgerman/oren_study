"""#6455 usage limits: the real week and 5-hour limits of the present plan. python3 tools/runner/test_limits_6455.py"""
import json, os, tempfile
from datetime import datetime, timezone
from pathlib import Path

os.environ["OREN_TEST"] = "1"
RUNS = Path(tempfile.mkdtemp()); os.environ["RUNNER_RUNS"] = str(RUNS)
import auto_lanes as A
import forecast as F
import limits as L
import pace as P
import usage_entities as UE

H, D = 3600, 86400
def il(s): return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp() - 2 * H      # Israel winter time
CFG = {"usage_double_until": "2027-01-03 00:00", "usage_double_factor": 2}
RESET = il("2027-01-02 17:00")
BUCKETS = [{"kind": "seven_day"}, {"kind": "five_hour"}]

# --- the readings of the issue (28 Dec, Israel): the week fell 23 -> 2 at 15:58, then about 1 point an hour
def s(t, week, busy=1, pct=None, reset=None): return {"at": il(t), "week": week, "busy": busy, "pct": pct, "reset": reset, "buckets": BUCKETS}
old = [s(f"2026-12-27 {h:02d}:00", w, 2) for h, w in ((17, 17), (23, 20))] + [s("2026-12-28 04:00", 21), s("2026-12-28 08:00", 23), s("2026-12-28 15:00", 23)]
new = [s("2026-12-28 15:58", 2), s("2026-12-28 17:00", 4), s("2026-12-28 18:00", 5), s("2026-12-28 20:00", 5), s("2026-12-28 21:00", 7), s("2026-12-28 22:12", 8)]
NOW = il("2026-12-28 22:12")
drop = L.last_drop(old + new, NOW)
assert drop == (il("2026-12-28 15:58"), 2.0), drop
assert L.last_drop([s("2026-12-28 10:00", 20), s("2026-12-28 10:05", 4), s("2026-12-28 10:10", 20)], NOW) is None      # one bad reading is no drop
assert L.epoch(old + new, NOW, CFG)[0] == il("2026-12-28 15:58")

ROWS = [{"entity": "#1 worker", "day_pct": 24.0}, {"entity": "#1 reviewer", "day_pct": 8.0}, {"entity": "orchestrator", "day_pct": 68.0}]
DROPPED = il("2026-12-28 15:58")
def table(rows=ROWS, at=NOW, split=None, window=True, day_rows=None):      # #6488: the table holds the 24 h rows and the rows since the drop
    t = {"at": at, "rows": rows if day_rows is None else day_rows, "split": split}
    if window: t["window"] = {"since": DROPPED, "rows": rows, "split": split}
    (RUNS / "usage_by_entity.json").write_text(json.dumps(t), encoding="utf-8")
def saved(**kw): (RUNS / F.SAVED).write_text(json.dumps({"at": il("2026-12-28 14:00"), "cost": 0.1, "base_h": 0.05, "busy": 2, "double_until": L.double_end(CFG), **kw}), encoding="utf-8")

# old costs are not used as they are: under 3 points since the drop = an estimate, never the old 0.1
table(); saved()
r = F.rates(old + new[:2], il("2026-12-28 17:00"), RUNS, save=False, cfg=CFG)
assert r["source"] == "estimate" and r["cost"] == F.DEFAULT_COST, r
# 3 points moved -> measured from the new samples only, no 12 h wait
r = F.rates(old + new, NOW, RUNS, save=False, cfg=CFG)
hours = (NOW - il("2026-12-28 15:58")) / H
assert r["source"] == "estimate" and r["points"] == 6 and abs(r["total_h"] - 6 / hours) < 1e-6, r      # #6488: a short window is an estimate
assert "(estimate)" in F.line(F.view(8.0, RESET, NOW, r, 96.0), r)
# #6488: rate and shares from the SAME window: the 24 h mix (mostly the orchestrator) does not split the burn since the drop
DAY_ROWS = [{"entity": "#1 worker", "day_pct": 5.0}, {"entity": "orchestrator", "day_pct": 95.0}]
table(day_rows=DAY_ROWS)
x = F.rates(old + new, NOW, RUNS, save=False, cfg=CFG)
assert x["by_cause"] == r["by_cause"] and x["base_h"] == r["base_h"], x
# no shares of that window in the table (an older table, another drop): never the 24 h shares, the saved cost as an estimate
table(window=False); saved()
x = F.rates(old + new, NOW, RUNS, save=False, cfg=CFG)
assert x["source"] == "estimate" and x["cost"] == F.DEFAULT_COST and x["base_h"] == 0.05, x
table()
# #6488: burn by cause adds up to the measured burn of the window
assert abs(sum(r["by_cause"].values()) - r["total_h"]) < 1e-3, r
# #6488: a one-off reviewer-eval run is named, adds up, and is not base burn (nor lane cost)
table(ROWS + [{"entity": "reviewer-eval", "day_pct": 100.0}])
ev = F.rates(old + new, NOW, RUNS, save=False, cfg=CFG)
assert abs(ev["by_cause"]["oneoff"] - ev["total_h"] / 2) < 1e-3 and abs(sum(ev["by_cause"].values()) - ev["total_h"]) < 1e-3, ev
assert abs(ev["base_h"] - r["base_h"] / 2) < 1e-3 and abs(ev["cost"] - r["cost"] / 2) < 1e-3, ev
assert L.split([{"entity": "reviewer-eval", "week_pct": 0.83}], None)["reviews"] == 0.83
table()
# 12 h after the drop the window is long enough: measured
late = new + [s("2026-12-29 05:00", 14)]
table(at=il("2026-12-29 05:00")); x = F.rates(old + late, il("2026-12-29 05:00"), RUNS, save=False, cfg=CFG)
assert x["source"] == "measured" and x["hours"] >= F.MIN_HOURS, x
table()
# a 1 point wobble is no drop: the burn window stays the 24 h of the shares
wob = [s("2026-12-28 00:00", 10), s("2026-12-28 08:00", 14), s("2026-12-28 09:00", 13), s("2026-12-28 21:00", 19)]
assert F.burned(wob, NOW)[1] == 20.0, F.burned(wob, NOW)

# #6488: the usage table itself holds the rows and the meter split since the drop
def put(name, lines): (RUNS / name).write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
put("usage_hist.jsonl", old + new)
put("usage_headless.jsonl", [{"ts": il("2026-12-28 09:00"), "entity": "orchestrator", "model": "sonnet", "tokens": 900},
                             {"ts": il("2026-12-28 17:00"), "entity": "#1 worker", "model": "sonnet", "tokens": 100}])
t = UE.compute(now=NOW, root=Path(tempfile.mkdtemp()), known={})
assert {x["entity"] for x in t["rows"]} == {"orchestrator", "#1 worker"}, t["rows"]
w = t["window"]
assert w["since"] == DROPPED and [(x["entity"], x["day_pct"]) for x in w["rows"]] == [("#1 worker", 100.0)] and w["split"]["burn"] == 6, w
(RUNS / "usage_hist.jsonl").unlink(); (RUNS / "usage_headless.jsonl").unlink()
table()
# the marginal cost of a further worker (work + its reviews), not the average burn per busy lane
assert abs(r["cost"] - r["total_h"] * 0.32 / r["busy"]) < 1e-3 and r["cost"] < r["total_h"] / r["busy"], r
# without a drop the 12 h rule stays
assert F.rates(new[1:], NOW, RUNS, save=False, cfg=CFG)["source"] != "measured"
# a plan change (other bucket kinds, seen twice) is a new epoch too
week_only = [{**x, "buckets": [{"kind": "seven_day"}]} for x in new[:3]]
assert L.epoch(week_only + new[3:], NOW, CFG) == (il("2026-12-28 20:00"), "plan change")
# #6711: after a 5-hour reset the reading holds only the weekly window for some minutes: no plan change, also not when the full set comes back
def w(t, kinds=BUCKETS): return {"at": il("2026-12-28 00:00") + t * 60, "buckets": kinds}
WEEK = [{"kind": "seven_day"}]
gap = [w(0), w(40), w(151, WEEK), w(152, WEEK), w(157), w(200), w(300)]
assert L.plan_changed(gap, NOW) is None and L.plan_changed(gap[:4], NOW) is None
assert L.plan_changed([w(0, WEEK), w(2, WEEK), w(8), w(90)], NOW) is None      # a history that starts inside the gap
# a set that lasts 30 minutes is a plan change, dated from its first reading
assert L.plan_changed([w(0), w(40), w(60, WEEK), w(89, WEEK)], NOW) is None
assert L.plan_changed([w(0), w(40), w(60, WEEK), w(90, WEEK)], NOW) == w(60)["at"]
# unrecorded use (his own chats, another user) is never worker cost
table(split={"calibrated": True, "burn": 7.0, "unexplained": 3.5})
half = F.rates(old + new, NOW, RUNS, save=False, cfg=CFG)
assert abs(half["cost"] - r["cost"] / 2) < 1e-3 and abs(half["total_h"] - r["total_h"]) < 1e-9, half
table()

# #6488: the owner's use above a normal day is already kept by the busy-day points (forecast.view `kept`): the base burn holds at most a normal day of it
import owner_days as O
def normal_days(pts): (RUNS / O.NAME).write_text(json.dumps({f"2026-12-{d}": {"pts": pts, "hour": 23} for d in (20, 21, 22)}), encoding="utf-8")      # Sun, Mon, Tue
OWN = {"calibrated": True, "burn": 7.0, "unexplained": 3.5}
table(ROWS + [{"entity": "owner-session", "day_pct": 100.0}], split=OWN)
free = F.rates(old + new, NOW, RUNS, save=False, cfg=CFG)
own = free["by_cause"]["other"] + free["by_cause"]["unknown"]
assert free["owner_h"] == own > 0.5, free      # no recorded normal day: nothing is capped
normal_days(2.4)      # a normal day: 2.4 points = 0.1 %/h
capped = F.rates(old + new, NOW, RUNS, save=False, cfg=CFG)
assert abs(capped["owner_h"] - 0.1) < 1e-9 and abs(capped["base_h"] - (free["base_h"] - own + 0.1)) < 1e-3, (free, capped)
assert capped["by_cause"] == free["by_cause"] and abs(sum(capped["by_cause"].values()) - capped["total_h"]) < 1e-3 and capped["cost"] == free["cost"], capped
off = F.rates(old + new, NOW, RUNS, save=False, cfg={**CFG, "owner_margin": {"enabled": False}})      # nothing is kept for them: nothing is counted twice
assert off["base_h"] == free["base_h"], off
normal_days(48.0)      # the owner's use is under a normal day (2 %/h): all of it stays
assert F.rates(old + new, NOW, RUNS, save=False, cfg=CFG)["base_h"] == free["base_h"]
# "they are idle" takes out of the base only the owner part the base holds
noon = il("2026-12-28 16:00")
flat = [s(f"2026-12-28 {h}:00", w) for h, w in ((12, 10), (13, 10), (14, 11), (15, 11), (16, 12))]
assert O.idle(flat, {"base_h": 0.5, "cost": 0.1, "busy": 1.0, "owner_h": 0.1, "by_cause": {"unknown": 0.5}}, noon)
assert not O.idle(flat, {"base_h": 0.5, "cost": 0.1, "busy": 1.0, "by_cause": {"unknown": 0.5}}, noon)      # rates saved before owner_h
# the week just reset, 1% used: a file saved without owner_h is capped too, so the saved heavy `unknown` does not hold the workers at 0
fresh = old + [s("2026-12-28 15:58", 1)]
then, soon = il("2026-12-28 16:30"), il("2026-12-28 16:30") + 100 * H
table(at=then); normal_days(2.4)
heavy = {"base_h": 0.6, "by_cause": {"unknown": 0.55, "control": 0.05}}
saved(**heavy)
x = F.rates(fresh, then, RUNS, save=False, cfg=CFG)
assert x["source"] == "estimate" and abs(x["base_h"] - 0.15) < 1e-9 and abs(x["owner_h"] - 0.1) < 1e-9, x
assert F.view(1.0, soon, then, x, 96.0)["lanes_that_fit"] >= 1 > F.view(1.0, soon, then, {**x, "base_h": 0.6}, 96.0)["lanes_that_fit"]
saved(**heavy, owner_h=0.55)      # capped (or not) when it was measured: never capped again
x = F.rates(fresh, then, RUNS, save=False, cfg=CFG)
assert x["base_h"] == 0.6 and x["owner_h"] == 0.55, x
# owner_h is scaled with the base that holds it
y = F.scaled(x, base_scale=0.5)
assert y["base_h"] == 0.3 and y["owner_h"] == 0.275, y
y = L.across(x, L.double_end(CFG) - H, L.double_end(CFG) + H, CFG)
assert abs(y["base_h"] / x["base_h"] - 1.5) < 1e-9 and abs(y["owner_h"] / x["owner_h"] - 1.5) < 1e-9, y
(RUNS / F.SAVED).unlink(); (RUNS / O.NAME).unlink(); table()

# --- the double period: a dated setting, tested at the border
END = il("2027-01-03 00:00")
assert L.double_end(CFG) == END and L.double_end({}) is None
r1 = {"cost": 0.2, "base_h": 0.1}
assert L.across(r1, END - 10 * H, END, CFG)["cost"] == 0.2                  # the week ends at the border: nothing changes
x = L.across(r1, END - 10 * H, END + 10 * H, CFG)                           # half of the hours left are after it
assert abs(x["cost"] - 0.3) < 1e-9 and abs(x["base_h"] - 0.15) < 1e-9 and x["raw"] == (0.2, 0.1), x
assert L.across(r1, END, END + 10 * H, CFG)["cost"] == 0.2                  # measured after the border: it already is the smaller limit
assert L.epoch([], END - 1, CFG) == (None, "") and L.epoch([], END, CFG) == (END, "double period ended")
(RUNS / F.SAVED).write_text(json.dumps({"at": END - H, "cost": 0.2, "base_h": 0.1, "double_until": END}), encoding="utf-8")
r = F.rates([], END + H, RUNS, save=False, cfg=CFG)
assert r["source"] == "estimate" and r["cost"] == 0.4 and r["base_h"] == 0.2, r
saved(double_until=None, at=NOW)                                            # the setting changed since the cost was learned
assert F.rates([], NOW, RUNS, save=False, cfg=CFG)["source"] == "estimate"

# --- the lane count: the smaller of what the week and the 5-hour window pay, from the same measured cost
five = {"pct": 14.0, "reset": NOW + 4 * H, "cap": 97.0, "k": 8.0, "cost": 0.25, "base": 0.25}
assert L.five_lanes(five, NOW) == 9                                         # (83/4 - 8*0.25) / (8*0.25) = 9.4
assert L.five_lanes({**five, "pct": 96.0}, NOW) == 0 and L.five_lanes(None, NOW) is None
def apply(pct, week):
    gv = {"lanes": 2, "n_lo": 1, "n_hi": 8, "week_pct": week, "week_reset": RESET, "why": "core"}
    g = {"ceiling": 8, "target": 100, "reserve": 0, "step": 8, "rates": {"cost": 0.25, "base_h": 0.25, "source": "measured"}, "five": {**five, "pct": pct}}
    return A.apply(gv, 2, new, NOW, g)
w = apply(14.0, 8.0)        # the week binds
assert w["auto"]["binding"] == "week" and w["lanes"] == w["auto"]["week_lanes"] < w["auto"]["five_lanes"], w["why"]
f = apply(93.0, 8.0)        # the 5-hour window binds, also under the floor of 1
assert f["auto"]["binding"] == "5h" and f["lanes"] == f["auto"]["five_lanes"] == 0 < f["auto"]["week_lanes"], f["why"]
assert f["auto"]["need_lanes"] == 0
for v in (w, f): assert "week pays" in v["why"] and "5h pays" in v["why"] and "binds" in v["why"], v["why"]
# the 30 min hold and the floor do not bring the 5-hour cut back
import runner as R
prev = {"lanes": 3, "lane_changed_at": NOW - 60}
assert R.decide_lanes({**f, "n_week": 3}, prev, {}, NOW)["lanes"] == 0
assert R.floor_clamp({**f, "need": 1.0}, 5, NOW)["lanes"] == 0
assert R.zero_note(f, NOW)["text"].startswith("0 lanes because the 5-hour window")

# --- through governor + cost_step: the week count holds no 5h cap, so the 5h window is named when it is the tighter one
def step(five_pct):
    usage = {"at": datetime.fromtimestamp(NOW, timezone.utc).isoformat(), "week_pct": 20.0, "week_reset": datetime.fromtimestamp(RESET, timezone.utc).isoformat(),
             "five_h_pct": five_pct, "five_h_reset": datetime.fromtimestamp(NOW + 4 * H, timezone.utc).isoformat()}
    rates = L.across({"cost": 0.30, "base_h": 0.05, "source": "measured", "k": 8.0}, NOW, RESET, {})
    gv = R.governor(usage, [], NOW, g={"b": 0.30, "b0": 0.05, "budget_only": True}, ready=10)
    return R.cost_step({**gv, "rates": rates}, gv["lanes"], [], NOW)
saved_cfg = dict(R.CFG); R.CFG.pop("usage_double_until", None)
empty, full = step(0.0), step(85.0)
R.CFG.clear(); R.CFG.update(saved_cfg)
assert full["auto"]["week_lanes"] == empty["auto"]["week_lanes"] == empty["lanes"], (empty["why"], full["why"])
assert full["auto"]["binding"] == "5h" and full["lanes"] == full["auto"]["five_lanes"] < full["auto"]["week_lanes"], full["why"]

# --- the calibration scales count once: both windows use the same cost
scaled = L.across(F.scaled({"cost": 0.2, "base_h": 0.1, "k": 8.0}, 1.5, 2.0), NOW, RESET, {})
fi = L.five_input({"rates": scaled, "pct": 50.0, "reset": NOW + 4 * H}, NOW, {"cap_5h": 97.0, "k": 8.0}, {})
assert (fi["cost"], fi["base"]) == (scaled["cost"], scaled["base_h"]), fi

# --- the line and the panel: both limits, percent, even pace since the drop, reset, binding one, measured or estimated
gv = {"week_pct": 8.0, "week_reset": RESET, "pct": 14.0, "reset": NOW + 4 * H, "rates": {"source": "estimate"}, "auto": {"binding": "5h", "target": 100, "reserve": 0}}
lim = L.summary(gv, old + new, NOW, 97.0, {"rows": [], "split": None})
assert lim["binding"] == "5h" and lim["estimate"] and lim["week"]["pct"] == 8 and lim["five"]["pct"] == 14, lim
assert abs(lim["week"]["even"] - (2 + 98 * (NOW - il("2026-12-28 15:58")) / (RESET - il("2026-12-28 15:58")))) < 1e-6, lim
assert abs(lim["five"]["even"] - 97 / 5) < 1e-6 and lim["week"]["reset"] == RESET
text = L.line(lim)
for word in ("week 8%", "5h 14%", "even pace", "resets", "5h binds", "estimate"): assert word in text, (word, text)
assert "measured" in L.line({**lim, "estimate": False})
assert "5h unknown" in L.line(L.summary({**gv, "pct": None, "reset": None}, [], NOW, 97.0, {}))
assert R.decision_line({**gv, "lanes": 1, "limits": lim}).count("5h binds") == 1 and "5h binds" in R.governor_text({**gv, "lanes": 1, "stop": False, "why": "w", "limits": lim})

# --- the split: workers, reviews, control roles, everything else; unknown is unknown, never 0
rows = [{"entity": "#1 worker", "week_pct": 2.4}, {"entity": "approver", "week_pct": 1.35}, {"entity": "orchestrator", "week_pct": 1.14},
        {"entity": "governor", "week_pct": 0.15}, {"entity": "owner-session", "week_pct": 0.22}]
sp = L.split(rows, None)
assert sp == {"workers": 2.4, "reviews": 1.35, "control": 1.29, "else": 0.22, "else_unknown": True}, sp
assert L.split(rows[:4], None)["else"] is None and "everything else unknown" in L.split_text(L.split(rows[:4], None))
sp = L.split(rows, {"calibrated": True, "burn": 7.0, "unexplained": 3.5})
assert sp["workers"] == 1.2 and sp["else"] == 3.61 and not sp["else_unknown"], sp
assert F.cause_of("owner-session") == "other"

# Codex runs use another account: never charged to the Claude quota
ev = [{"ts": NOW - 900, "issue": 1, "event": "start", "model": "gpt-5.5"}, {"ts": NOW - 600, "issue": 1, "event": "worker_done", "model": "gpt-5.5"},
      {"ts": NOW - 500, "issue": 1, "event": "review_pass", "review_model": "opus"},
      {"ts": NOW - 400, "issue": 2, "event": "start", "model": "sonnet"}, {"ts": NOW - 100, "issue": 2, "event": "worker_done", "model": "sonnet"}]
assert [x["entity"] for x in UE.cloud_rows(ev, NOW - D)] == ["#1 reviewer", "#2 worker"]
assert [x for x in UE.build([{"entity": "#3 worker", "model": "gpt-5.5", "tokens": 9, "ts": NOW}, {"entity": "x", "model": "sonnet", "tokens": 1, "ts": NOW}], 1.0)
        if x["entity"] == "#3 worker"] == []

# --- "far behind / ahead of pace" counts from the drop, not from Saturday
st = P.evaluate(8, RESET, old + new, NOW, 14)
assert abs(st["target"] - (2 + 14 * (NOW - il("2026-12-28 15:58")) / D)) < 1e-6 and st["level"] == "ahead", st
assert P.evaluate(8, RESET, [], NOW, 14)["level"] == "behind"               # no drop seen: the week's start, as before

# --- the sample keeps both values from the bucket shape
assert L.five_of({"buckets": [{"kind": "five_hour", "pct": 12, "reset": "r"}]}) == (12, "r") and L.five_of({"five_h_pct": 5, "five_h_reset": "x"}) == (5, "x")
assert L.five_ratio([s("2026-12-28 21:00", 7, pct=6, reset="a"), s("2026-12-28 22:12", 10, pct=30, reset="a")], 0, 5.0) == 8.0
assert L.five_ratio([], 0, 5.0) == 5.0

# the real config holds the dated setting. #6799: the official end is 3 Jan 16:00 PT = 4 Jan 02:00 Israel = 00:00 UTC
import localcfg
real = L.double_end(localcfg.load(Path(__file__).resolve().parent))
assert real == datetime(2027, 1, 4, 0, 0, tzinfo=timezone.utc).timestamp(), real
print("ok test_limits_6455")
