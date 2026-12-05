"""#1342 (step 13 of #1332) lanes from the measured cost per agent. Run: python3 tools/runner/test_lane_cost.py
Lanes = (budget per hour - control use per hour) / use per busy agent-hour, inside the floor and the maximum; under pace it can raise lanes; the owner's
lane override always wins; the AI governor only orders issues and has no say in the count; one simulated week: no lockout, no idle day, well used."""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-lane-cost-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys, json, time; sys.argv.append("--dry-run")
from pathlib import Path
import lane_cost as LC
import pace as P
import runner as r; r.CFG["auto_lanes"] = False      # #2412: this suite tests the old measured-cost / pace / override rules (auto_lanes = false)

H, D = 3600, 86400
NOW = 1_800_000_000
RESET = NOW + 3.5 * D                       # 3.5 days into the week: the pace target is 49 points
def S(at, week, busy=0, stages=0): return {"at": at, "week": week, "busy": busy, "stages": stages}

# --- measure(): control use per hour from the passes with no busy lane, cost per busy agent-hour net of it
#     control 0.1 %/h, one busy agent costs 0.3 %/h on top; a sample every 30 min over 24 h, week meter in exact points
def hist_true(control=0.1, cost=0.3, hours=24, busy_of=lambda h: 0 if h < 8 else 2, start=10.0, step=0.5):
    out, w, t = [], start, NOW - hours * H
    while t <= NOW:
        h = (t - (NOW - hours * H)) / H
        b = busy_of(h)
        out.append(S(t, w, b))
        w += (control + cost * b) * step; t += step * H
    return out
m = LC.measure(hist_true(), NOW)
assert abs(m["control"] - 0.1) < 0.01 and abs(m["cost"] - 0.3) < 0.01, m                 # both recovered from the samples
assert m["busy_h"] > 10 and m["idle_h"] >= 7, m
assert LC.measure(hist_true(busy_of=lambda h: 2), NOW)["control"] is None                  # no idle pass: control unknown (not 0)
assert abs(LC.measure(hist_true(busy_of=lambda h: 2), NOW)["cost"] - 0.35) < 0.01          # ... so the cost is the gross (0.1 + 2 x 0.3) / 2 agents (control counted as 0)
assert LC.measure([], NOW)["cost"] is None and LC.measure(hist_true(busy_of=lambda h: 0), NOW)["cost"] is None   # no history / never busy: unknown
assert LC.measure(hist_true(hours=1), NOW)["cost"] is None                                  # less than the minimum of busy hours: unknown
assert LC.measure([S(NOW - 2 * H, 10, 2), S(NOW, 10, 2)] * 3, NOW)["cost"] is None         # the meter did not move enough (whole points): unknown, never 0
assert LC.measure(hist_true(cost=0.0), NOW)["cost"] is None                                 # a cost that measures as nothing: unknown (never a division by ~0)
# a running review / test / resolve run (`stages`) is a busy agent too (as in burn_fit)
_st = [{**x, "busy": 0, "stages": 2 if x["busy"] else 0} for x in hist_true()]
assert abs(LC.measure(_st, NOW)["cost"] - 0.3) < 0.01
# a gap longer than an hour and the weekly reset (the meter drops) are skipped, not counted
_h = hist_true(); _off = _h[20]["week"] - 1.0
for _x in _h[20:]: _x["week"] -= _off                                                      # the meter dropped to 1 at sample 20 = the weekly reset
assert abs(LC.measure(_h, NOW)["cost"] - 0.35) < 0.02          # only the samples after the reset count (no idle pass among them: gross cost)
_gap = [x for i, x in enumerate(hist_true()) if not 30 <= i <= 40]                         # 5 h hole in the samples
assert abs(LC.measure(_gap, NOW)["cost"] - 0.3) < 0.02

# --- budget per hour: land on the daily pace target 24 h from now; under pace it is more, ahead it is less, never negative, never past C
d = 14.0
assert abs(LC.budget_h(49.0, RESET, NOW, d, 94) - d / 24) < 1e-9                              # on pace: the daily budget spread over the day
assert LC.budget_h(40.0, RESET, NOW, d, 94) > LC.budget_h(49.0, RESET, NOW, d, 94)            # behind: raises
assert abs(LC.budget_h(40.0, RESET, NOW, d, 94) - (49 + 14 - 40) / 24) < 1e-9
assert LC.budget_h(55.0, RESET, NOW, d, 94) < d / 24                                          # ahead: lowers
assert LC.budget_h(90.0, RESET, NOW, d, 94) == 0.0                                            # far ahead: nothing, never negative
assert LC.budget_h(10.0, RESET, NOW, d, 12) <= (12 - 10) / 24 + 1e-9                          # never aims past C (99 - reserve)
assert LC.budget_h(None, RESET, NOW, d, 94) is None and LC.budget_h(49, None, NOW, d, 94) is None and LC.budget_h(49, NOW - 5, NOW, d, 94) is None
assert LC.budget_h(49.0, RESET, NOW, 0, 94) is None                                           # pace target off (usage_pace_daily = 0): no budget to follow

# --- plan(): the formula, floor and maximum
assert LC.plan(0.8, 0.1, 0.3, 1, 9) == 2                                                      # (0.8 - 0.1) / 0.3 = 2.33 -> 2
assert LC.plan(1.3, 0.1, 0.3, 1, 9) == 4                                                      # 4.0
assert LC.plan(0.8, None, 0.3, 1, 9) == 3                                                     # control unknown = 0 (the cost is then gross)
assert LC.plan(0.05, 0.1, 0.3, 1, 9) == 1                                                     # budget under the control use: the FLOOR, not 0
assert LC.plan(0.0, 0.1, 0.3, 1, 9) == 1 and LC.plan(0.05, 0.1, 0.3, 2, 9) == 2              # floor is the configured one
assert LC.plan(9.0, 0.1, 0.3, 1, 5) == 5 and LC.plan(9.0, 0.1, 0.3, 1, 5) <= 5               # MAXIMUM wins over the formula
assert LC.plan(9.0, 0.1, 0.3, 3, 2) == 3                                                      # floor beats a maximum under it (the core's N_hi >= N_lo anyway)

# --- apply(): the governor decision; every fallback keeps the core's own count
core = {"lanes": 3, "stop": False, "n_lo": 1, "n_hi": 8, "c": 94.0, "week_pct": 40.0, "week_reset": RESET, "why": "week 40%", "need": 1.0, "ready": 9}
G = {"daily": 14, "step": 2}
hist = hist_true()
gv = LC.apply(core, 3, hist, NOW, G, prev=3)
assert 1 <= gv["lanes"] <= 8 and gv["rule"] == "measured cost" and gv["cost"]["lanes"] == gv["lanes"], gv
assert "measured cost" in gv["why"] and "per busy agent-hour" in gv["why"] and gv["why"].endswith("week 40%"), gv["why"]
# the exact count: behind (40 vs the 49 target): budget (63 - 40)/24 = 0.958 %/h -> (0.958 - 0.1) / 0.3 = 2.86 -> 3 lanes
assert gv["lanes"] == 3, gv
_beh = LC.apply({**core, "week_pct": 20.0}, 1, hist, NOW, G, prev=3)
assert _beh["lanes"] == 5 and _beh["lanes"] > gv["lanes"], _beh                              # far behind: raised, but by at most `step` (2) per pass
assert LC.apply({**core, "week_pct": 20.0}, 1, hist, NOW, G, prev=None)["lanes"] == 6       # no previous count: no step limit (budget (63-20)/24 = 1.79 -> 5.6 -> 6)
_ahd = LC.apply({**core, "week_pct": 56.0}, 5, hist, NOW, G, prev=3)
assert _ahd["lanes"] < gv["lanes"] and _ahd["lanes"] >= 1, _ahd                              # ahead: fewer, never under the floor
assert LC.apply({**core, "week_pct": 90.0}, 5, hist, NOW, G, prev=2)["lanes"] == 1           # far ahead: the floor (the pace brake is a separate step)
assert LC.apply({**core, "n_hi": 2, "week_pct": 20.0}, 1, hist, NOW, G, prev=2)["lanes"] == 2     # maximum = the core's N_hi (ready work, 5h cap, ceiling)
assert LC.apply({**core, "n_lo": 2, "week_pct": 90.0}, 1, hist, NOW, G, prev=2)["lanes"] == 2     # floor = the core's N_lo
# fallbacks: the core's count comes back (and so does NOT the AI's)
for why, c, hh, g in (("no measure", core, [], G), ("no week reset", {**core, "week_reset": None}, hist, G), ("no week pct", {**core, "week_pct": None}, hist, G),
                      ("pace target off", core, hist, {**G, "daily": 0}), ("no bounds", {k: v for k, v in core.items() if k != "n_hi"}, hist, G)):
    f = LC.apply({**c, "lanes": 9, "ai": {"lanes": 9}}, 4, hh, NOW, g, prev=3)
    assert f["lanes"] == 4 and f.get("rule") != "measured cost" and "cost" not in f, (why, f)
_stop = LC.apply({**core, "stop": True, "lanes": 0}, 0, hist, NOW, G, prev=3)
assert _stop["lanes"] == 0 and _stop["stop"], _stop                                          # a stop is never lifted by the formula
_none = LC.apply(core, 3, None, NOW, G, prev=3); assert _none["lanes"] == 3                  # a broken history changes nothing, raises nothing
_bad = LC.apply(core, 3, [{"at": "x", "week": "y"}, None, 5], NOW, G, prev=3); assert _bad["lanes"] == 3
# the AI governor has no say: whatever it answered (more or fewer lanes), the count is the measured one (or the core's)
for ai_lanes in (0, 1, 8, 99):
    a = LC.apply({**core, "lanes": ai_lanes, "ai": {"lanes": ai_lanes, "order": [5, 7]}}, 3, hist, NOW, G, prev=3)
    assert a["lanes"] == gv["lanes"] and a["ai"]["order"] == [5, 7], (ai_lanes, a)         # its ORDER of the issues stays, its lanes are ignored
print("ok #1342 formula, floor, maximum, fallbacks, AI has no say (pure)")

# --- inside governor_pass: the owner's override wins, the AI overlay cannot move the count, the lane override is the off switch
import ai_governor as AG
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def put_usage(week, now):
    (r.RUNS / "usage.json").write_text(json.dumps({"five_h_pct": None, "week_pct": week, "at": iso(now - 30), "week_reset": iso(RESET)}))
def put_hist(now, rows):
    (r.RUNS / "usage_hist.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows), encoding="utf-8")
def clean():
    for f in ("usage.json", "governor.json", "override.json", "usage_hist.jsonl", "pace.json"): (r.RUNS / f).unlink(missing_ok=True)
_old = (AG.maybe_start, AG.overlay, r.DRY, r.CFG.get("ai_governor"), P.DEFAULT_DAILY)
AG.maybe_start = lambda *a: None
r.CFG["ai_governor"] = True       # #2479: off by default; this test is about the overlay not setting the count
try:
    for dry in (True, False):
        r.DRY = dry
        clean(); put_usage(40.0, NOW); put_hist(NOW, hist)
        AG.overlay = lambda g, now, labels: g                                                  # no AI
        base = r.governor_pass(2, now=NOW, ready=20, models={"sonnet": 2})
        assert base["rule"] == "measured cost" and base["cost"]["lanes"] == base["lanes"] and not base["stop"], base
        assert "measured cost" in r.decision_line(base, 2) or "measured cost" in base["why"], base
        for says in (0, 1, 9):                                                                 # an AI step that answers any lane count
            clean(); put_usage(40.0, NOW); put_hist(NOW, hist)
            AG.overlay = lambda g, now, labels, _s=says: {**g, "lanes": _s, "ai": {"order": [5], "lanes": _s}}
            g = r.governor_pass(2, now=NOW, ready=20, models={"sonnet": 2})
            assert g["lanes"] == base["lanes"] and (dry or g["ai"]["order"] == [5]), (dry, says, g)    # the same count; its issue ORDER still goes through (the dry run has no AI step)
        # the owner's override wins over the measured count (and the AI): lanes N and the other modes
        for mode, want in (("1", 1), ("6", 6)):
            clean(); put_usage(40.0, NOW); put_hist(NOW, hist)
            (r.RUNS / "override.json").write_text(json.dumps(r.override_make(mode, NOW)))
            g = r.governor_pass(2, now=NOW, ready=20, models={"sonnet": 2})
            assert g["lanes"] == min(want, g["n_hi"]) and g["override"]["n"] == int(mode), (dry, mode, g)
        # the week hard stop stays whatever the formula says
        clean(); put_usage(97.5, NOW); put_hist(NOW, hist)
        g = r.governor_pass(2, now=NOW, ready=20, models={"sonnet": 2}); assert g["stop"], g
    # off switch = the existing lane override: `lanes N` / `normal`: `normal` leaves the count to the formula, `lanes N` fixes it (checked above)
    # a broken or missing history file: the core's count, no error
    r.DRY = True
    clean(); put_usage(40.0, NOW); (r.RUNS / "usage_hist.jsonl").write_text("not json\n{]\n", encoding="utf-8")
    AG.overlay = lambda g, now, labels: g
    g = r.governor_pass(2, now=NOW, ready=20, models={"sonnet": 2}); assert g.get("rule") != "measured cost" and g["lanes"] >= 1, g
    # the pace brake (far ahead) stays the one 0 and the pace never double-cuts a count that already follows its target
    clean(); put_usage(40.0, NOW); put_hist(NOW, hist)
    (r.RUNS / "pace.json").write_text(json.dumps({"level": "ahead", "diff": 5.6, "target": 34.4, "far": 7, "at": NOW}))
    g = r.governor_pass(2, now=NOW, ready=20, models={"sonnet": 2})
    assert g["rule"] == "measured cost" and "pace ahead" not in g["why"] and g["pace"]["level"] == "ahead", g
    (r.RUNS / "pace.json").write_text(json.dumps({"level": "far", "diff": 12, "target": 28, "far": 7, "brake_until": NOW + 1800, "at": NOW}))
    g = r.governor_pass(2, now=NOW, ready=20, models={"sonnet": 2}); assert g["lanes"] == 0 and g.get("pace_brake"), g
finally:
    AG.maybe_start, AG.overlay, r.DRY = _old[:3]
    if _old[3] is None: r.CFG.pop("ai_governor", None)
    else: r.CFG["ai_governor"] = _old[3]
    clean()
print("ok #1342 governor_pass: override wins, AI has no say, stop and brake unchanged")

# --- one simulated week (hourly passes): the true cost of an agent hour 0.25 %/h, control 0.15 %/h, work always ready.
#     The meter is read in whole points (as the panel does); the first day has no measure yet (the core's 2 lanes).
def week(true_cost, true_ctl, daily=14.0, ready=True, core_lanes=2, c=94.0, week_stop=97.0, hours=168):
    start = RESET - 7 * D; w = 0.0; hist, lanes_seq, prev = [], [], core_lanes
    for k in range(hours):
        t = start + k * H
        busy = prev                                                                            # the lanes planned last pass are the busy ones now
        hist.append(S(t, float(int(w)), busy))                                                 # whole-point reading
        core = {"lanes": core_lanes, "stop": w >= week_stop, "n_lo": 1 if ready else 0, "n_hi": 8, "c": c, "week_pct": float(int(w)), "week_reset": RESET, "why": "w"}
        g = LC.apply(core, core_lanes, hist[-48:], t, {"daily": daily, "step": 2}, prev=prev)
        n = 0 if core["stop"] else g["lanes"]
        lanes_seq.append(n); prev = n
        w += true_ctl + true_cost * busy                                                       # the meter moves with the agents busy NOW (one pass behind the plan)
    return w, lanes_seq
w_end, seq = week(0.25, 0.15)
assert min(seq) >= 1, "an hour with no lane while work was ready: " + str(seq)                   # no idle hour, so no idle day
assert all(sum(seq[d * 24:(d + 1) * 24]) >= 24 for d in range(7)), [sum(seq[d * 24:(d + 1) * 24]) for d in range(7)]
assert 80 <= w_end < 97, w_end                                                                  # well used, never at the week stop (no lockout)
# a costly agent (0.4 %/h; one lane is then already about the whole daily budget): the lanes come down by themselves, still no lockout and no idle hour
w2, seq2 = week(0.4, 0.15); assert min(seq2) >= 1 and w2 < 97, (w2, seq2)
# a cheap one (0.05 %/h): it raises the lanes (to the maximum) instead of leaving the budget unused
w3, seq3 = week(0.05, 0.15); assert max(seq3) > 2 and w3 < 97, (w3, max(seq3))
print(f"ok #1342 one simulated week: ends at {w_end:.0f}%, lanes {min(seq)}..{max(seq)}, no idle hour, no lockout")
