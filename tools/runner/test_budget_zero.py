"""#3501 budget 0: the governor may set 0 workers for hours when the week would run out before the reset, and restarts them by itself.
Run: python3 tools/runner/test_budget_zero.py
Seams (public behaviour only): budget_zero.apply (the decision), runner.budget_zero_step / governor_now / pass_choice / zero_note / gov_hold (what the pass and the
status read), usage_alarms.evaluate, idle_kind.check, week_fill.tick, sos.blocker + budget_zero.quiet_counts (the alarms), governor.entry / status (the log)."""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-budget-zero-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys, json; sys.argv.append("--dry-run")
import budget_zero as B
import runner as r
import israel_time

H = 3600
RESET = 1_800_000_000
RATES = {"base_h": 0.1, "cost": 0.3, "busy": 3.0, "source": "measured"}
def gv(week, hours_left, **k):
    return {"lanes": 3, "stop": False, "n_lo": 1, "n_hi": 12, "week_pct": week, "week_reset": RESET, "rates": RATES, "why": "auto", "rule": "auto lanes", "at": RESET - hours_left * H, **k}
NOW = RESET - 100 * H          # 100 h before the reset
TARGET = 100.0

# 1. no room for a nonstop worker and little spare: share = (100 - 85 - 0.1 x 100) / (0.3 x 100) = 0.167 < 0.30: 0 workers with the restart time
g = B.apply(gv(85.0, 100), NOW, TARGET, False)
assert g["lanes"] == 0 and not g["stop"] and g["rule"].startswith("budget zero"), g
z = g["budget_zero"]
assert abs(z["forecast"] - 125.0) < 1e-6 and z["enough"] is True and abs(z["share"] - 5 / 30) < 1e-9, z
# restart = when the share is back at 0.45: h = spare / (0.45 x cost) = 5 / 0.135 = 37.04 h left -> 62.96 h from now
t_full = B.restart(gv(85.0, 100), NOW, TARGET)[0]
assert abs((t_full - NOW) / H - (100 - 5 / 0.135)) < 0.01, t_full
# #3993: a zero lasts to the end of the Israel day at most; the next day starts fresh
assert z["until"] == min(t_full, B.next_day(NOW)) and z["until"] <= B.next_day(NOW) and z["until"] > NOW, z
assert "worker off" in z["text"]

# 2. #3541 thresholds (W at 100 h left: share = (90 - W) / 30)
assert "budget_zero" not in B.apply(gv(70.0, 100), NOW, TARGET, False), "share 0.67, worker on: it goes on (part-time is enough)"
assert "budget_zero" not in B.apply(gv(80.0, 100), NOW, TARGET, False), "share 0.33, worker on: above 0.30 it goes on"
assert B.apply(gv(82.0, 100), NOW, TARGET, False)["lanes"] == 0, "share 0.27 < 0.30: no new starts"
assert B.apply(gv(80.0, 100), NOW, TARGET, True)["lanes"] == 0, "share 0.33, worker off: waits for 0.45"
assert "budget_zero" not in B.apply(gv(76.0, 100), NOW, TARGET, True), "share 0.467 >= 0.45, worker off: start one"
assert B.apply(gv(77.0, 100), NOW, TARGET, True)["lanes"] == 0, "share 0.433 < 0.45: still off"
nz = gv(60.0, 100)    # share 1.0: the normal rule, no zero, whatever the memory says
assert "budget_zero" not in B.apply(nz, NOW, TARGET, True) and "budget_zero" not in B.apply(nz, NOW, TARGET, False)
assert B.apply(nz, NOW, TARGET, False)["lanes"] == 3
ns = B.apply(gv(95.0, 100), NOW, TARGET, False)       # spare = 100 - 95 - 10 < 0: no spare gives 0
assert ns["lanes"] == 0 and ns["budget_zero"]["enough"] is False and ns["budget_zero"]["until"] == RESET
on = B.apply(gv(78.0, 100), NOW, TARGET, False)       # worker on: the log says until when it runs
assert on["lanes"] == 3 and "worker on" in on["why"] and "no new starts" in on["why"], on["why"]
# a heavy chat week shrinks the share: the same hour with 15 more kept points turns the worker off
assert B.apply({**gv(70.0, 100), "owner_kept": 15.0}, NOW, TARGET, False)["lanes"] == 0

# 3. room again: it restarts by itself (no person): the 0 ends at the time it named, week meter moving by the base burn only
t_end = t_full
w_end = 85.0 + 0.1 * (t_end - NOW) / H
hl = (RESET - t_end) / H
assert "budget_zero" not in B.apply(gv(w_end, hl), t_end + 60, TARGET, True), "at the named time the share is 0.45: workers start again"
w_before = 85.0 + 0.1 * (t_end - 2 * H - NOW) / H
assert B.apply(gv(w_before, (RESET - t_end) / H + 2), t_end - 2 * H, TARGET, True)["lanes"] == 0, "two hours before it is still 0"
nb = B.apply(gv(40.0, 100, lanes=2), NOW, TARGET, True)
assert nb["lanes"] == 2 and "budget_zero" not in nb, "no budget zero: the lane count of the auto plan is untouched"

# 4. spare allowance near the reset is not left unused: 3 h left, 90 %: one worker ends at 91 %, so no zero, the auto plan's lanes stay
n3 = B.apply(gv(90.0, 3, lanes=4), RESET - 3 * H, TARGET, False)
assert n3["lanes"] == 4 and "budget_zero" not in n3, n3
assert B.apply(gv(97.9, 3, lanes=4), RESET - 3 * H, TARGET, False)["lanes"] == 4, "a worker's 1.2 points still fit under 100"

# 2b. #3993 a new day = a fresh share: yesterday's zero does not hold today (start at the off share, not the on share); same day it does
assert B.same_day(NOW, NOW + 60) and not B.same_day(NOW, B.next_day(NOW) + 1) and not B.same_day(None, NOW)
assert B.next_day(NOW) - NOW <= 86400 and B.next_day(NOW) > NOW
assert B.apply(gv(80.0, 100), NOW, TARGET, True)["lanes"] == 0, "same day: still waits for the on share"
assert "budget_zero" not in B.apply(gv(80.0, 100), NOW, TARGET, False), "new day (no zero today): share 0.33 >= off share, workers run"
# 2c. #3993 a carried cost (not measured) never switches workers off; a measured one does
carried = {**RATES, "source": "carried"}
assert "budget_zero" not in B.apply({**gv(85.0, 100), "rates": carried}, NOW, TARGET, False), "carried rate: no zero"
assert B.apply({**gv(85.0, 100), "rates": {**RATES, "cost": 1.75, "source": "carried"}}, NOW, TARGET, False).get("lanes") == 3
assert B.apply(gv(85.0, 100), NOW, TARGET, False)["lanes"] == 0, "measured: still the same decision"
# 2c2. #4012 a carried cost with no spare at all (week truly spent): the weekly-reset zero still applies; the floor-of-1 rule (#4035) still wins after the brake
cz = B.apply({**gv(95.0, 100), "rates": carried}, NOW, TARGET, False)
assert cz["lanes"] == 0 and cz["budget_zero"]["until"] == RESET and cz["budget_zero"]["enough"] is False, cz
assert B.apply({**gv(95.0, 100), "rates": carried}, NOW, TARGET, False, mem={"since": NOW - B.BRAKE_S - 1})["lanes"] == 1, "brake used up: the floor worker runs, carried or not"
# 2c3. #3993 (2 Jan 2027, 17:07 to 18:05): week 1% used, 167 h left, and costs measured only in the old week: an estimate alone never holds the workers of a new week
WK = RESET - 7 * 86400
new = WK + H
guess = {"base_h": 0.39, "cost": 1.26, "busy": 1.0, "at": WK - 20 * H, "source": "estimate"}
def young(week, now=new, **k): return {**gv(week, (RESET - now) / H), "rates": {**guess, **k.pop("rates", {})}, "owner_kept": 53.0, **k}
assert B.share_of(young(1.0), new, TARGET)[1] < 0, "the estimate says: no spare, the week is over budget"
n0 = B.apply(young(1.0), new, TARGET, False)
assert n0["lanes"] == 3 and "budget_zero" not in n0 and "no 0 on an estimate alone" in n0["why"], n0
assert B.apply(young(1.0), new, TARGET, True)["lanes"] == 3, "a 0 that already holds ends at once"
assert B.apply(young(1.0), new + H, TARGET, True, mem={"since": new - 60})["lanes"] == 3, "after the brake the count is the plan's, not the floor"
for src in ("carried", "default"):
    assert B.apply(young(1.0, rates={"source": src}), new, TARGET, False)["lanes"] == 3, src
assert B.apply(young(4.0, rates={"at": new}), new, TARGET, False)["lanes"] == 3, "the first 3 points of the week are still an estimate"
d3 = WK + 50 * H
assert B.apply(young(5.0, d3), d3, TARGET, False)["lanes"] == 3, "day 3 and still nothing measured in this week"
# the other half: what was measured in this week, and a meter that is really used up, still switch the workers off
assert B.apply(young(1.0, rates={"source": "measured", "at": new}), new, TARGET, False)["lanes"] == 0
assert B.apply(young(5.0, d3, rates={"source": "carried", "at": WK + 20 * H}), d3, TARGET, False)["lanes"] == 0, "carried, but measured in this week (#4012)"
spent = B.apply(young(48.0), new, TARGET, False)
assert spent["lanes"] == 0 and spent["budget_zero"]["until"] == RESET, "used + the owner's kept points fill the week: really spent"
assert B.apply(young(1.0, stop=True), new, TARGET, False)["stop"] is True
# 2d. #3993 the restart time counts the base burn while waiting: week meter moving by the base burn only reaches the on share exactly at `until`
u, _ = B.restart(gv(85.0, 100), NOW, TARGET)
w_u = 85.0 + 0.1 * (u - NOW) / H
assert abs(B.share_of(gv(w_u, (RESET - u) / H), u, TARGET)[0] - B.ON_SHARE) < 1e-6
# no spare at all: the weekly reset, not the day end
assert B.apply(gv(95.0, 100), NOW, TARGET, False)["budget_zero"]["until"] == RESET

# 5. the reason and the time are shown
text = z["text"]
assert "week budget" in text and israel_time.fmt(z["until"])[5:] in text and "125" in text, text
assert r.zero_note(g, NOW)["text"] == text and r.zero_note(g, NOW)["until"] == z["until"]
line = r.decision_line(g, 0, NOW); assert "0 lanes" in line and israel_time.fmt(z["until"])[5:] in line, line
h = r.gov_hold(g, NOW); assert h["rule"].startswith("budget zero") and h["resume"] == israel_time.fmt(z["until"])[5:], h
assert "NO REASON" not in str(r.zero_note(g, NOW))
# 5b. 0 workers alone is not enough: the status says reviews and control sessions go on, and it lasts until the weekly reset
gn = B.apply(gv(99.5, 50), RESET - 50 * H, TARGET, False)
zn = gn["budget_zero"]
assert gn["lanes"] == 0 and zn["enough"] is False and zn["until"] == RESET, zn
assert "reviews" in zn["text"] and "control" in zn["text"] and "weekly reset" in zn["text"] and "over its target" in zn["text"] and "near" not in zn["text"], zn["text"]

# 6. never a guess and never over a stop: no measured rates, a stop, no week reading -> the decision is untouched
assert "budget_zero" not in B.apply({**gv(85.0, 100), "rates": None}, NOW, TARGET, False)
assert B.apply({**gv(85.0, 100), "stop": True}, NOW, TARGET, False).get("lanes") == 3
assert "budget_zero" not in B.apply({**gv(85.0, 100), "week_pct": None}, NOW, TARGET, False)
assert "budget_zero" not in B.apply(gv(85.0, 100), RESET + 1, TARGET, False)
assert B.apply({**gv(85.0, 100), "owner_kept": 10.0}, NOW, TARGET, False)["budget_zero"]["forecast"] > 134, "the owner's kept points count"
assert B.apply(None, NOW, TARGET, False) is None

# 7. the runner step reads the config target and the previous governor.json (hysteresis state) and never raises
r.CFG["auto_week_goal"] = 100; r.CFG["auto_week_reserve"] = 0
s1 = r.budget_zero_step(gv(85.0, 100), NOW, prev_zero=False)
assert s1["lanes"] == 0 and s1["budget_zero"]["target"] == 100.0, s1
assert r.budget_zero_step({"junk": 1}, NOW, prev_zero=False) == {"junk": 1}
r.CFG["budget_zero"] = False
assert r.budget_zero_step(gv(85.0, 100), NOW, prev_zero=False)["lanes"] == 3, "owner break-glass: config budget_zero = false turns the rule off"
r.CFG.pop("budget_zero")

# 8. governor_now (what the pass and the watchdog read) carries the flag; an end that has passed makes the 0 stale at once (like the pace brake)
fresh = {**g, "at": __import__("time").time()}
fresh["budget_zero"] = {**z, "until": fresh["at"] + 5 * H}
(r.RUNS / "governor.json").write_text(json.dumps(fresh), encoding="utf-8")
gn_ = r.governor_now(); assert gn_["lanes"] == 0 and gn_["budget_zero"] is True and gn_["stop"] is False, gn_
stale = {**fresh, "budget_zero": {**z, "until": fresh["at"] - 5}}
(r.RUNS / "governor.json").write_text(json.dumps(stale), encoding="utf-8")
gn2 = r.governor_now(); assert gn2["lanes"] >= 1 and not gn2.get("budget_zero"), gn2
import watchdog as W
now_t = fresh["at"] + 10
assert not W.gov_stale(fresh, now_t, startable=2), "a budget 0 is a known 0: not recomputed at every tick"
assert W.gov_stale(stale, now_t), "its end has passed: recompute now"
assert B.over(stale, now_t) and not B.over(fresh, now_t) and B.held(fresh, now_t) and not B.held(stale, now_t)

# 9. starts: a budget 0 holds new P0 and express worker starts and the fast path; runs already going finish (a tester wait keeps its run); canary and the owner's own order go on
def iss(n, *labels): return {"number": n, "labels": ["pack", "ready-for-agent", *labels], "createdAt": "2026-12-10T10:00:00Z", "body": "## Acceptance\n1. x\n", "title": f"t{n}"}
r.EXPRESS = 1; r.FAST_LOCAL = 0; r.CANARY_SLOT = 1; r.FAST_LANES = 2
issues = [iss(1), iss(2, "express", "P0"), iss(3, "express"), iss(4, "fast-path"), iss(5, "owner-now"), iss(6, "canary"), iss(7)]
none_locked = lambda n: False
gv0 = {"lanes": 0, "stop": False, "pace_far": False, "pct": None, "week_pct": 70.0, "limit_hit": False, "shift": 0}
def starts(g, tester=None):
    return sorted(c["number"] for c, _ in r.pass_choice(issues, 0, g["lanes"], g, 0, none_locked, where=lambda n: "remote", off=lambda n: False, tester=tester))
base = starts({**gv0, "lanes": 0})
assert {2, 4, 5, 6} <= set(base) and not ({1, 3, 7} & set(base)), f"without a budget 0 the P0 extra lane, the fast path, the owner order and the canary start at 0 lanes (existing rules): {base}"
held = starts({**gv0, "budget_zero": True})
assert not ({1, 2, 3, 4, 7} & set(held)), f"budget 0 holds P0, express, the fast path and normal work: {held}"
assert starts({**gv0, "lanes": 3, "budget_zero": True}) == held, "also when some lane count is still in the file"
assert {5, 6} <= set(held), f"the owner's own order and the canary probe still start: {held}"
# the automatic undo of a broken deploy (the issue the post-deploy tour opens) still starts during a budget 0, while it starts without one
import tester as T
act = T.tour_fail_actions("repro", "abc1234def", "t", "pass", game=True)
assert act["undo"] is True
undo = {"number": 99, "labels": act["labels"], "title": act["title"], "body": act["body"], "createdAt": "2026-12-10T10:00:00Z"}
assert B.is_undo(undo) and not B.is_undo(iss(2, "express", "P0")) and not B.is_undo({**undo, "labels": ["P0", "bug"]})
issues.append(undo)
assert 99 in starts({**gv0, "lanes": 0}) and 99 in starts({**gv0, "budget_zero": True}), "the undo starts in a budget 0"
assert not ({1, 2, 3, 4, 7} & set(starts({**gv0, "budget_zero": True}))), "others stay held"
issues.pop()
assert starts({**gv0, "budget_zero": True}, tester=lambda n: n == 1) == sorted(set(held) | {1}), "a run that only waits for its tester is a run already going"

# 10. the alarms stay quiet during a budget 0 and work again after it
import usage_alarms as U, idle_kind, week_fill as WF, sos, lane_count as LC
ug = {"week_pct": 70.0, "week_reset": NOW + 100 * H, "need": 0.0, "n_hi": 1, "lanes": 0, "b": 0.3, "b0": 0.1, "mode": "week-only"}
hist = [{"at": NOW - i * 1200, "week": 70.0 - 0.1 * i / 3, "busy": 0} for i in range(30, -1, -1)]
def names(f): return sorted(x[0] for x in f)
stz = {"stopped_since": NOW - 3600, "idle_since": NOW - 3600}
f_on, _ = U.evaluate({**ug, "budget_zero": {"until": NOW + 3 * H}}, 0, hist, NOW, dict(stz), live=(3, 0, 0))
assert not ({"STOPPED", "IDLE", "UNDERUSE", "BEHIND", "PACE"} & set(names(f_on))), names(f_on)
f_off, _ = U.evaluate(ug, 0, hist, NOW, dict(stz), live=(3, 0, 0))
assert "STOPPED" in names(f_off), "after the budget 0 the stopped alarm works again"
f_idle_on, _ = U.evaluate({**ug, "lanes": 2, "budget_zero": {"until": NOW + H}}, 1, hist, NOW, {"idle_since": NOW - 3600}, live=(3, 1, 2))
assert "IDLE" not in names(f_idle_on)
f_idle_off, _ = U.evaluate({**ug, "lanes": 2}, 1, hist, NOW, {"idle_since": NOW - 3600}, live=(3, 1, 2))
assert "IDLE" in names(f_idle_off)
# starved lanes: 0 running, 0 allowed is quiet (allowed 0); after the restart (allowed 1, ready work) it alarms again
stv = {}
assert idle_kind.check(stv, 0, 0, 3, NOW) is None and idle_kind.check(stv, 0, 0, 3, NOW + 3600) is None
assert idle_kind.check(stv, 0, 1, 3, NOW + 4000) is None and idle_kind.check(stv, 0, 1, 3, NOW + 4000 + 11 * 60), "after the restart a starved lane alarms again"
# the week-fill alarm: the forecast is under the target because the workers wait on purpose: quiet while held, works after
fc = {"recent": 90.0, "target": 100.0}; sent = []
stw = {}
for k in range(5): WF.tick(NOW + k * 900, fc, 3, 0, stw, sent.append, sent.append, held=True)
assert sent == [], sent
for k in range(5, 9): WF.tick(NOW + k * 900, fc, 3, 0, stw, sent.append, sent.append, held=False)
assert sent and "WEEK FILL ALARM" in sent[-1], sent
# the SOS stall: ready work and no lane for STALL_MIN is the factory stalled, except while the budget holds it on purpose
c = {"ready": 3, "raw": 3, "refusal": ""}
assert B.quiet_counts(c, False) == c and B.quiet_counts(c, True)["ready"] == 0 and B.quiet_counts(c, True)["raw"] == 0
sst = {"idle_since": NOW - 3 * 3600}
assert sos.blocker(NOW, dict(sst), 0, c["ready"], [], None, 0, c["raw"]), "no zero: an idle factory with ready work is an SOS"
q = B.quiet_counts(c, True)
assert sos.blocker(NOW, dict(sst), 0, q["ready"], [], None, 0, q["raw"]) is None, "budget 0: no SOS"
# a run already going above the allowed 0: the over-cap warning stays quiet
assert LC.check({}, 1, 0, 3, "governor", NOW, extra=B.extra_running(1, True))[0] is None
assert LC.check({}, 1, 0, 3, "governor", NOW, extra=B.extra_running(1, False))[0]["kind"] == "over"

# 11. the decision log and the status say why and until when
import governor as GL
rec = GL.entry(g, NOW, {"working": 0, "labels": []})
assert rec["allowed"] == 0 and rec["zero"] == text and rec["rule"].startswith("budget zero"), rec
GL.write(rec, r.RUNS)
out = GL.status(NOW + 1, r.RUNS)
assert "0 workers" in out or "0 lanes" in out
assert israel_time.fmt(z["until"])[5:] in out and "week budget" in out, out

# 12. the whole pass (governor_pass, the real chain): it writes the 0, the one-line decision and the text the panel shows; it restarts by itself when the forecast has room
import time
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
hist_rows = [{"at": NOW - i * 1800, "pct": None, "week": round(85.0 - 0.2 * i, 2), "busy": 3, "stages": 0, "lanes": 3} for i in range(48, -1, -1)]
for f in ("usage.json", "usage_hist.jsonl", "governor.json"): (r.RUNS / f).unlink(missing_ok=True)
(r.RUNS / "usage.json").write_text(json.dumps({"five_h_pct": None, "week_pct": 85.0, "at": iso(NOW - 30), "week_reset": iso(RESET)}))
(r.RUNS / "usage_hist.jsonl").write_text("".join(json.dumps(x) + "\n" for x in hist_rows), encoding="utf-8")
r.measured_rates = lambda hist, now: RATES
gp = r.governor_pass(3, now=NOW, ready=5, waiting=5)
assert gp["lanes"] == 0 and gp.get("budget_zero") and not gp["stop"], gp
assert "0 lanes" in r.decision_line(gp, 3, NOW) and "week budget" in r.governor_text(gp), (r.decision_line(gp, 3, NOW), r.governor_text(gp))
print("budget zero ok")

# 12. #4035 the floor wins: a budget 0 is a brake of at most 1 h; then one worker runs until the next Israel day
z0 = B.apply(gv(85.0, 100), NOW, TARGET, False)
assert z0["lanes"] == 0 and z0["budget_zero"]["since"] == NOW, z0
z1 = B.apply(gv(85.0, 100), NOW + 1800, TARGET, True, mem={"since": NOW})
assert z1["lanes"] == 0 and z1["budget_zero"]["since"] == NOW, "inside the hour the zero goes on and keeps its start"
if B.same_day(NOW, NOW + 3600):
    z2 = B.apply(gv(85.0, 100), NOW + 3600, TARGET, True, mem={"since": NOW})
    assert z2["lanes"] == 1 and "budget_zero" not in z2 and z2["budget_zero_capped"] == NOW + 3600 and "floor 1" in z2["why"], z2
    z3 = B.apply(gv(85.0, 100), NOW + 5400, TARGET, False, mem={"since": None, "capped": NOW + 3600})
    assert z3["lanes"] == 1 and "budget_zero" not in z3, "no new zero the same day after the brake"
z4 = B.apply(gv(85.0, 100), B.next_day(NOW) + 60, TARGET, False, mem={"since": NOW, "capped": NOW + 3600})
assert z4["lanes"] == 0, "the next day starts fresh"
d1 = B.next_day(NOW) + 60
y = B.apply(gv(85.0, 100), d1, TARGET, False, mem={"since": NOW})
assert y["lanes"] == 0 and y["budget_zero"]["since"] == d1, "a zero across midnight starts its brake at the new day"
y2 = B.apply(gv(85.0, 100), d1 + 3600, TARGET, True, mem={"since": y["budget_zero"]["since"]})
assert y2["lanes"] == 1 and "budget_zero" not in y2, y2
print("ok #4035 budget 0 brake of 1 h, floor wins")

# 13. #4035 persisted state: the real governor_pass chain over a temp runs folder, passes one after the other
def usage_at(t, week): (r.RUNS / "usage.json").write_text(json.dumps({"five_h_pct": None, "week_pct": week, "at": iso(t - 30), "week_reset": iso(RESET)}))
def gj(): return json.loads((r.RUNS / "governor.json").read_text(encoding="utf-8"))
r.DRY = False      # the dry-run switch returns before the file write; this test needs the real write of governor.json
T0 = NOW
if not B.same_day(T0, T0 + 5400): T0 = B.next_day(NOW) + 600      # keep the three passes inside one Israel day
(r.RUNS / "governor.json").unlink(missing_ok=True)
usage_at(T0, 85.0); p1 = r.governor_pass(3, now=T0, ready=5, waiting=5)
s1 = gj()
assert p1["lanes"] == 0 and s1["budget_zero"]["since"] == T0 and not s1.get("budget_zero_capped"), s1
usage_at(T0 + 3600, 85.0); p2 = r.governor_pass(3, now=T0 + 3600, ready=5, waiting=5)
s2 = gj()
assert p2["lanes"] == 1 and "budget_zero" not in s2 and s2["budget_zero_capped"] == T0 + 3600, s2      # one hour later: the brake is used up, floor
# #6592 share between off (0.30) and on (0.45): week 78.2 -> share about 0.40: room came back, so the count rises the same day; the cap mark stays
usage_at(T0 + 5400, 78.2)
sh = B.share_of({**gj(), "rates": RATES, "week_pct": 78.2, "week_reset": RESET}, T0 + 5400, TARGET)[0]
assert B.OFF_SHARE < sh < B.ON_SHARE, sh
p3 = r.governor_pass(3, now=T0 + 5400, ready=5, waiting=5)
s3 = gj()
assert p3["lanes"] == p3["formula_lanes"] and s3["budget_zero_capped"] == T0 + 3600 and "budget_zero" not in s3 and "floor lifted" in s3["why"], (p3, s3)
usage_at(T0 + 7200, 10.0); p4 = r.governor_pass(3, now=T0 + 7200, ready=5, waiting=5)      # #5995 a full recovery (share >= 1) the same day: the formula's count, the cap mark stays
s4 = gj()
assert p4["lanes"] == p4["formula_lanes"] > 1 and s4["budget_zero_capped"] == T0 + 3600 and "budget_zero" not in s4, s4
print("ok #4035 capped survives in governor.json across passes")

# 14. #5995 after the brake: a forecast with room (share >= 1) lifts the floor of 1; the mark of the day stays, so no second 0
USED = {"since": None, "capped": NOW - 60}
def after(g_, mem=USED, now=NOW): return B.apply(g_, now, TARGET, False, mem=mem)
room, tight = gv(60.0, 100, lanes=5), gv(85.0, 100, lanes=5)      # share 1.0 and 0.17
a = after(room)
assert a["lanes"] == 5 and a["budget_zero_capped"] == NOW - 60 and "budget_zero" not in a, a
assert "floor lifted" in a["why"] and "forecast" in a["why"] and "owner boost" not in a["why"], a["why"]
# #6592 ONE rule: after the brake the line is the normal one for a running worker (share >= off), not a second line of its own
back = after(gv(78.2, 100, lanes=5))       # share about 0.39: under 1 (and under the on share), above off
assert back["lanes"] == 5 and "floor lifted" in back["why"] and back["budget_zero_capped"] == NOW - 60 and "budget_zero" not in back, "room comes back after the brake: the count rises without waiting for midnight: %s" % back
assert after(gv(82.0, 100, lanes=5))["lanes"] == 1, "share 0.27 < off: the floor only, and never a second 0 the same day"
assert after({**gv(85.0, 100, lanes=5), "rates": {**RATES, "source": "carried"}})["lanes"] == 5, "a carried cost switches nothing off, after the brake either"
by_since = after(room, mem={"since": NOW - B.BRAKE_S})
assert by_since["lanes"] == 5 and by_since["budget_zero_capped"] == NOW, "the pass that ends the brake may lift at once and still marks the day"
fl = after(tight)
assert fl["lanes"] == 1 and "floor 1" in fl["why"] and "floor lifted" not in fl["why"], fl
for miss in ({"rates": None}, {"week_pct": None}, {"week_reset": None}, {"week_reset": NOW - 1}):
    m = after({**room, **miss})
    assert m["lanes"] == 1 and m["budget_zero_capped"] == NOW - 60 and "floor lifted" not in m["why"], (miss, m)
st = after({**room, "lanes": 0, "stop": True})
assert st["lanes"] == 0 and st["stop"] is True and st["budget_zero_capped"] == NOW - 60, "the stop holds, and the day's mark survives it"
assert after(tight, mem={"since": NOW - 60})["lanes"] == 0

# 14b. the real chain: one pass after the other through governor.json, rules through gov_rules.json
import gov_rules as GR
def rule(kind, lanes, by, at):
    st, ru, text = GR.add_rule(GR.load(r.RUNS), kind, lanes, 2, "test", by, at, RESET, quote="use the whole week" if by == GR.OWNER else ""); assert ru, text
    GR.save(st, r.RUNS)
def no_rules(): (r.RUNS / GR.NAME).unlink(missing_ok=True)
def one(t, week, capped=None, **k):
    if capped: (r.RUNS / "governor.json").write_text(json.dumps({"lanes": 1, "at": t - 300, "budget_zero_capped": capped, "week_reset_seen": RESET}), encoding="utf-8")
    usage_at(t, week); out = r.governor_pass(3, now=t, ready=7, waiting=7); s = gj()
    assert s["lanes"] == out["lanes"] and s["budget_zero_capped"] == CAP and "budget_zero" not in s, s
    return s
CAP = T0 + 3600; t = T0 + 4000
# 25 Dec 12:33: the base burn is corrected, the share still under 1, the brake used up
no_rules(); rule("boost", 3, GR.OWNER, t - 60)
s = one(t, 82.0, capped=CAP); assert s["lanes"] == 1 and s["owner_lanes"] == 3 and "floor lifted" not in s["why"], s
# The forecast recovers, then tightens again. A new owner order applies subject to the budget.
no_rules()
s = one(t, 10.0, capped=CAP); assert s["lanes"] == s["formula_lanes"] > 1 and "floor lifted" in s["why"], s
s = one(t + 300, 85.0); assert s["lanes"] > 1 and s["formula_lanes"] == 1, s
rule("boost", 2, GR.OWNER, t + 400)
s = one(t + 600, 85.0); assert s["lanes"] == 1 and s["owner_lanes"] == 2, s
no_rules()
s = one(t + 900, 85.0); assert s["lanes"] == 1, s
# what the earlier steps held or lowered stays, with room in the week (share >= 1) and the brake used up
rule("cap", 2, GR.OWNER, t); s = one(t + 60, 10.0, capped=CAP); assert s["lanes"] == 2, s
no_rules(); rule("pause", 0, GR.OWNER, t); s = one(t + 60, 10.0, capped=CAP); assert s["lanes"] == 0 and s["pause_until"], s
no_rules()
s = one(t + 60, 99.9, capped=CAP); assert s["stop"] and "floor" not in s["why"] and "0 lanes" in s["line"], s      # the week stop, and the mark goes on after it
s = one(t + 1860, 85.0); assert s["lanes"] == 1, s
print("ok #5995 the forecast lifts the floor after the brake")

# 15. #6592 the two readings of 29 Dec (8% on 28 Dec 22:02, 36% on 29 Dec 20:52, Israel time; 3.0% used since the budget day began at 17:00, week reset Sat 17:00)
import auto_lanes, forecast as F
def il(text):
    import calendar
    t = calendar.timegm(time.strptime(text, "%Y-%m-%d %H:%M")); return float(t - israel_time.offset_hours(t) * H)
first, day_start, t2, reset2 = il("2026-12-28 22:02"), il("2026-12-29 17:00"), il("2026-12-29 20:52"), il("2027-01-02 17:00")
def between(a, wa, b, wb): return [{"at": a + (b - a) * i / 8, "week": wa + (wb - wa) * i / 8, "busy": 2} for i in range(9)]
two = between(first, 8.0, day_start, 33.0)[:-1] + between(day_start, 33.0, t2, 36.0)
USE = [{"entity": "#1 worker", "day_pct": 40.0}, {"entity": "#1 reviewer", "day_pct": 10.0}, {"entity": "orchestrator", "day_pct": 30.0}, {"entity": "other", "day_pct": 20.0}]
m = F.measure(USE, two, t2)
assert m and abs(m["total_h"] - 1.23) < 0.02, m
def planned(rates):
    g0 = {"stop": False, "lanes": 24, "n_lo": 1, "n_hi": 24, "week_pct": 36.0, "week_reset": reset2, "why": "w", "rates": rates, "ready": 6}
    return auto_lanes.apply(g0, 24, two, t2, {"step": 2, "ceiling": 24, "target": 99.0, "reserve": 3.0, "day_max": 18.0, "rates": rates})
one_now = planned(m)
assert one_now["lanes"] == 1 and abs(one_now["auto"]["used"] - 3.0) < 1e-6, one_now
need = r.wait_text(one_now, 5, t2)
assert need.startswith("5 ready tasks wait: 60 points and 92 h left in the week, one worker costs %.2f%%/h, everything else uses %.2f%%/h; for one more: " % (m["cost"], m["base_h"])), need
assert "everything else must fall to " in need and need.count(". ") == 0, need
line_at = float(need.split("everything else must fall to ")[1].split("%")[0])
assert planned({**m, "base_h": line_at - 0.01})["lanes"] == 2 and planned({**m, "base_h": line_at + 0.01})["lanes"] == 1, "a second worker is allowed exactly when the other use falls to what the sentence says (%s)" % line_at
print("ok #6592 the two readings")

# 16. #6592 ready work waiting 30 minutes: ONE sentence in the lane line and on the console card
import console_now as CN
r.DRY = False; no_rules(); (r.RUNS / "governor.json").unlink(missing_ok=True)
def waits(t, ready): usage_at(t, 60.0); r.governor_pass(3, now=t, ready=ready, waiting=ready); return gj()
w0 = waits(T0, 40)
assert w0["wait_since"] == T0 and "wait_text" not in w0 and "ready tasks wait" not in w0["line"], w0
assert "wait_text" not in waits(T0 + 1500, 40), "not yet 30 minutes"
w1 = waits(T0 + 1800, 40)
say = w1["wait_text"]
assert w1["wait_since"] == T0 and "ready tasks wait" in say and "for one more: " in say and say in w1["line"] and say in w1["text"], w1
assert say in CN.payload("o/r", {}, w1["text"], False, "")["state"]["governor"], "the console card shows the whole sentence (it cuts the line at 300)"
w2 = waits(T0 + 2100, 0)
assert "wait_since" not in w2 and "wait_text" not in w2 and "ready tasks wait" not in w2["line"], "nothing waits: nothing is said"
# who holds the count is what must change
base = {**w1, "stop": False}
assert "the owner's order of 1" in r.wait_text({**base, "owner_lanes": 1, "lanes": 1, "formula_lanes": 5}, 3, T0)
assert "safety stop" in r.wait_text({**base, "stop": True}, 3, T0)
assert "5-hour window" in r.wait_text({**base, "auto": {**base["auto"], "binding": "5h"}}, 3, T0)
assert "not measured" in r.wait_text({**base, "rates": None, "auto": None}, 3, T0)
# the 30-minute hold is named only when it keeps the count down
hold = {**base, "lane_hold_until": T0 + 600, "owner_lanes": 24, "lanes": 2}
assert "30-minute hold" in r.wait_text({**hold, "formula_lanes": 4}, 3, T0)
for formula in (2, 1):
    assert "30-minute hold" not in r.wait_text({**hold, "formula_lanes": formula}, 3, T0), formula
assert "the owner's order of 2" in r.wait_text({**hold, "owner_lanes": 2, "formula_lanes": 4}, 3, T0), "the owner holds it, not the hold"
# a budget 0 ends with its 1 h brake at the latest
zero = lambda since, until: r.wait_text({**base, "lanes": 0, "budget_zero": {"since": since, "until": until}}, 3, T0)
assert f"(expected {r._clock(T0 - 600 + B.BRAKE_S)}, by itself)" in zero(T0 - 600, T0 + 40 * H)
assert f"(expected {r._clock(T0 + 900)}, by itself)" in zero(T0 - 600, T0 + 900)
# the week budget is gone: the hold ends at the weekly reset, as the same decision's `why` says, never at the brake's or the 30-minute hold's end
gone = B.apply({**base, "lanes": 3, "week_pct": 99.5, "rates": {**base["rates"], "source": "measured"}}, T0, 99.0, mem={"since": T0 - B.BRAKE_S + 60})
z = gone["budget_zero"]
assert not z["enough"] and z["until"] == base["week_reset"] and z["since"] + B.BRAKE_S == T0 + 60, gone
at_reset = israel_time.fmt(base["week_reset"])[5:]
assert f"wait until the weekly reset {at_reset}" in gone["why"], gone["why"]
for held_too in ({}, {"lane_hold_until": T0 + 600, "owner_lanes": 24, "formula_lanes": 4}):
    said = r.wait_text({**gone, **held_too}, 3, T0)
    assert said.endswith(f"for one more: the weekly reset must come ({at_reset}, by itself)"), said
print("ok #6592 why ready work waits")
r.DRY = True
