"""#710 usage alarms: each rule fires once on fakes, repeats only after 3 h, nothing fires on an on-pace series.
Run: python3 tools/runner/test_usage_alarms.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import json, sys
import usage_alarms as U, pace as _P0
_P0._cfg_span = lambda: 24 * 3600      # #2579: these #1654/#1384 cases are shaped for a 24 h slope; the 8 h default is tested in test_slope_window.py

T0 = 1_800_000_000; H = 3600
reset = T0 + 50 * H
# on pace: W 50, 50 h left, b 0.2, b0 0.1, 4 busy of 4 lanes, need 0.5/h; full speed (n_hi 4) = 50 + 0.9*50 = 95 >= 94, proj 95 < 100
def gv(**k): return {"week_pct": 50.0, "week_reset": reset, "need": 0.5, "n_hi": 4, "lanes": 4, "b": 0.2, "b0": 0.1, "mode": "week-only", **k}
def hist(rate, now=T0, hours=3.2, w=50.0):   # week-% per hour burn, samples every 20 min up to now (w = value at now)
    return [{"at": now - i * 1200, "week": w - rate * i / 3, "busy": 4} for i in range(int(hours * 3), -1, -1)]
names = lambda f: [r for r, _, _ in f]
ev = lambda g, busy=4, h=None, st=None, now=T0: U.evaluate(g, busy, h if h is not None else hist(0.5), now, st)

# nothing fires on an on-pace series (also over 6 h of ticks)
st = {}
for k in range(36):
    w = 50 + 0.9 * k / 6      # the week burns at b*4 + b0 = 0.9 %/h
    f, st = ev(gv(week_pct=w), st=st, now=T0 + k * 600, h=hist(0.9, T0 + k * 600, w=w))
    assert f == [], f

# UNDERUSE: full speed ends below 94 (n_hi 1: 50 + 0.3*50 = 65); text has the number and a fix
f, _ = ev(gv(n_hi=1)); assert names(f) == ["UNDERUSE"], f
assert "65%" in f[0][1] and "Fix:" in f[0][1], f[0][1]
# OVERUSE (#1384: only from a slope of 24 h, never the prior burn): 1.1 %/h over 26 h -> 50 + 1.1*50 = 105
f, _ = ev(gv(), busy=10, h=hist(1.1, hours=26)); assert "OVERUSE" in names(f) and "105%" in dict((r, t) for r, t, _ in f)["OVERUSE"]
f, _ = ev(gv(), busy=10, h=hist(0.5)); assert "OVERUSE" not in names(f)          # 10 busy lanes but only 3 h of samples: the prior burn (155%) raises no alarm
# #2979: week 60, 80 h left, n_hi 0, base 0.3/h, burn measured 124 %: only OVERUSE; with a calm burn only UNDERUSE, never 'full speed'
g29 = gv(week_pct=60.0, week_reset=T0 + 80 * H, n_hi=0, b0=0.3, rates={"x": 1}, week_projected=124.0)
f, _ = ev(g29, busy=4); assert names(f) == ["OVERUSE"], f
g29 = gv(week_pct=60.0, week_reset=T0 + 80 * H, n_hi=0, b0=0.3, week_projected=95.0)
f, _ = ev(g29, busy=0); u = dict((r, t) for r, t, _ in f)
assert "UNDERUSE" in u and "OVERUSE" not in u and "full speed" not in u["UNDERUSE"] and "ready queue is empty" in u["UNDERUSE"] and "84%" in u["UNDERUSE"], f
# STALE
f, _ = ev(gv(stale_since=T0 - 600)); assert names(f) == ["STALE"] and "Fix:" in f[0][1], f
# PLAN CHANGED is info only, once at the change
f, st = ev(gv(mode="5h+week"), st={"mode": "week-only"}); assert names(f) == ["PLAN CHANGED"] and f[0][2] is True and st["mode"] == "5h+week"
f, st = ev(gv(mode="5h+week"), st=st); assert f == []
# IDLE (#1067): from LIVE data (ready issues, busy lanes now), 20 min; never from the governor file's lanes/need
st = {}
LV = lambda ready=3, busy=2, lanes=4: (ready, busy, lanes)
def evl(live, st, now, g=None): return U.evaluate(g or gv(), 4, hist(0.5, now), now, st, live=live)
f, st = evl(LV(), st, T0); assert "IDLE" not in names(f)
f, st = evl(LV(), st, T0 + 19 * 60); assert "IDLE" not in names(f)
f, st = evl(LV(), st, T0 + 21 * 60); assert "IDLE" in names(f) and "2 of 4" in f[names(f).index("IDLE")][1]
_t = f[names(f).index("IDLE")][1]; assert "Cause:" in _t and "3 issue(s) are ready" in _t, _t      # #3118: the alarm names the holder, not only "check the pass"
f, st = evl(LV(busy=4), st, T0 + 30 * 60); assert "idle_since" not in st            # lanes full again: the clock resets
f, st = evl(LV(ready=0), {}, T0); f, st = evl(LV(ready=0), st, T0 + 40 * 60); assert "IDLE" not in names(f)   # nothing ready: not idle
# a stale pass line (governor.json says 2 of 4 busy, need > 0) without live data never fires IDLE
f, st = ev(gv(), busy=2, st={}, now=T0); f, st = ev(gv(), busy=2, st=st, now=T0 + 90 * 60); assert "IDLE" not in names(f)
# the stuck-pass case: governor.json is old/stale (no week data), live data still fires at 20 min
f, st = evl(LV(), {}, T0, g={"stale_since": T0 - 3600}); f, st = evl(LV(), st, T0 + 21 * 60, g={"stale_since": T0 - 3600}); assert "IDLE" in names(f)
assert U.CFG["idle_min"] == 20
# BEHIND: burn 0.1/h vs need 0.5 (< 50%)
f, _ = ev(gv(), h=hist(0.1)); assert "BEHIND" in names(f) and "0.10%/h" in dict((r, t) for r, t, _ in f)["BEHIND"], f
f, _ = ev(gv(), h=hist(0.1)[-3:]); assert "BEHIND" not in names(f)                     # too little data: no alarm
f, _ = ev(gv(), h=[{"at": T0 - 3 * H, "week": 90.0, "busy": 4}, {"at": T0, "week": 50.0, "busy": 4}]); assert "BEHIND" not in names(f)  # week reset: no alarm

# once per rule per 3 h
found = [("UNDERUSE", "x", False), ("PLAN CHANGED", "y", True)]
t1, sent = U.due(found, {}, T0); assert len(t1) == 2
t2, sent = U.due(found, sent, T0 + 2 * H); assert t2 == []
t3, sent = U.due(found, sent, T0 + 3 * H + 1); assert len(t3) == 2
assert U.active({"UNDERUSE": T0}, found, T0 + H) == ["UNDERUSE"]                      # info rules never show on the panel line
assert U.active({"UNDERUSE": T0}, found, T0 + 4 * H) == []

# tick end to end: files in, one send per rule, repeat only after 3 h, panel line + clear when quiet
R = U.RUNS; R.mkdir(exist_ok=True)
(R / "governor.json").write_text(json.dumps(gv(n_hi=1)), encoding="utf-8")
(R / "usage_hist.jsonl").write_text("".join(json.dumps(h) + "\n" for h in hist(0.5)), encoding="utf-8")
sent_msgs = []
snd = lambda x: sent_msgs.append(x)
def tk(now): return U.tick(tell=snd, send=snd, now=now, hist=hist(0.5, now), live=(0, 0, 0), wake=lambda k, t: sent_msgs.append(f"{k}: {t}"))   # #3311: a governor kind wakes the governor (one line), no owner push; fresh samples every time
a = tk(T0); assert len(a) == 1 and len(sent_msgs) == 1 and a[0].startswith("UNDERUSE"), a
assert U.line() == " · ALARM: UNDERUSE", U.line()
assert tk(T0 + 2 * H) == []
assert len(tk(T0 + 3 * H + 5)) == 1
(R / "governor.json").write_text(json.dumps(gv(week_pct=53.0)), encoding="utf-8")
tk(T0 + 3 * H + 10); assert U.line() == "", U.line()
print("usage_alarms ok")

# #1288: frozen time never counts for the STOPPED and IDLE clocks, and nothing is sent while frozen
def tkz(now, live, frozen=False, span=None, h=None):
    fs = lambda a, b: (b - a) if frozen else (max(0, min(b, span[1]) - max(a, span[0])) if span else 0)
    return U.tick(tell=snd, send=snd, now=now, hist=hist(0.5, now), live=live, frozen=frozen, frozen_s=fs, wake=lambda k, t: sent_msgs.append(f"{k}: {t}"))
(R / "governor.json").write_text(json.dumps(gv(week_pct=53.0)), encoding="utf-8")
(R / U.STATE).unlink(missing_ok=True); sent_msgs[:] = []
T1 = T0 + 100 * H
for live, rule in (((3, 0, 4), "STOPPED"), ((3, 2, 4), "IDLE")):
    (R / U.STATE).unlink(missing_ok=True); sent_msgs[:] = []
    tkz(T1, live); tkz(T1 + 5 * 60, live)                                  # 5 min of 'nothing runs' / 'lanes idle'
    for m in range(10, 5 * 60, 5): tkz(T1 + m * 60, live, frozen=True)     # frozen 5 h, the tick still called: no alarm
    assert not [x for x in sent_msgs if rule in x], (rule, sent_msgs)
    tkz(T1 + 5 * 3600 + 60, live)                                          # first tick after unfreeze: the clock restarts (only ~6 min counted)
    assert not [x for x in sent_msgs if rule in x], (rule, "alarm right after unfreeze", sent_msgs)
    tkz(T1 + 5 * 3600 + 30 * 60, live)                                     # still nothing runs 30 min later: a real alarm
    assert [x for x in sent_msgs if rule in x], (rule, "a real stop still alarms", sent_msgs)
    # the watchdog skipped the ticks (frozen, no tick at all): the span given to the next tick is left out as well
    (R / U.STATE).unlink(missing_ok=True); sent_msgs[:] = []
    tkz(T1, live); tkz(T1 + 5 * 60, live)
    tkz(T1 + 5 * 3600, live, span=(T1 + 10 * 60, T1 + 5 * 3600 - 60))
    assert not [x for x in sent_msgs if rule in x], (rule, "skipped ticks", sent_msgs)
print("ok #1288 usage alarms leave frozen time out")

# #1116 (as changed by #1654/#1384): OVERUSE uses the governor's week_projected only together with its slope name; a number without one (an older file, a 6 h fit) and the prior burn raise nothing
f, _ = ev(gv(week_pct=7.0, b0=0.5, week_projected=40.0, burn_b=0.0), busy=4); assert "OVERUSE" not in names(f), f   # 4 busy lanes, measured burn: no false alarm
f, _ = ev(gv(week_projected=212.0, b0=1.22, burn_b=0.0, week_slope="24 h slope"), busy=4); t = dict((r, t) for r, t, _ in f)["OVERUSE"]
assert "212%" in t and "24 h slope" in t, t
f, _ = ev(gv(week_projected=212.0, b0=1.22, burn_b=0.0), busy=4); assert "OVERUSE" not in names(f), f      # no slope name: an unstable 6 h number is not trusted
f, _ = ev(gv(), busy=10, h=hist(0.5)); assert "OVERUSE" not in names(f), f
print("ok #1116")

# #1137 STOPPED: ready work and 0 running for 15 min (also with 0 lanes, where IDLE can never fire)
assert U.CFG["stopped_min"] == 15
for lanes in (0, 4):
    f, st = evl((3, 0, lanes), {}, T0); assert "STOPPED" not in names(f)
    f, st = evl((3, 0, lanes), st, T0 + 14 * 60); assert "STOPPED" not in names(f)
    f, st = evl(None, st, T0 + 14 * 60 + 30); assert "STOPPED" not in names(f) and "stopped_since" in st   # GitHub unreadable once: the clock stays
    f, st = evl((3, 0, lanes), st, T0 + 15 * 60); assert "STOPPED" in names(f), f
    t = dict((r, t) for r, t, _ in f)["STOPPED"]; assert "3 issue(s)" in t and f"{lanes} lanes" in t and "Fix:" in t, t
    f, st = evl((3, 0, lanes), st, T0 + 40 * 60); assert "STOPPED" in names(f) and "IDLE" not in names(f), f   # one alarm, not two
    f, st = evl((3, 1, lanes), st, T0 + 41 * 60); assert "STOPPED" not in names(f) and "stopped_since" not in st
f, st = evl((0, 0, 4), {}, T0); f, st = evl((0, 0, 4), st, T0 + 60 * 60); assert "STOPPED" not in names(f)    # nothing ready
print("ok #1137 stopped alarm")
# #1306 the usage alarms say how much of the burn is the system's own and how much is outside it (the split sentence from usage_split)
_sp = "Split of the last 24 h (10.0 week points): system 6.0 (60%), owner's other sessions on this PC 2.0 (20%), outside this PC or not recorded 2.0 (20%, at least)"
for _kw in (dict(g=gv(n_hi=1), busy=4, h=hist(0.5), rule="UNDERUSE"), dict(g=gv(), busy=10, h=hist(1.1, hours=26), rule="OVERUSE"),
            dict(g=gv(need=2.0), busy=4, h=hist(0.1), rule="BEHIND")):
    _f0, _ = U.evaluate(_kw["g"], _kw["busy"], _kw["h"], T0, {})
    _f1, _ = U.evaluate(_kw["g"], _kw["busy"], _kw["h"], T0, {}, split=_sp)
    _t0, _t1 = dict((r, t) for r, t, _ in _f0).get(_kw["rule"]), dict((r, t) for r, t, _ in _f1).get(_kw["rule"])
    assert _t0 and _t1 and _sp in _t1 and _sp not in _t0, (_kw["rule"], names(_f0), _t1)
print("ok #1306 alarms carry the split")

# #1654: the OVERUSE alarm projects from a slope over at least 24 h and names it; the 6 h fit (here 131%) is never the number
def hist_pw(now=T0, w_now=50.0):   # samples every 20 min for 26 h: 0.96 %/h up to 6 h ago, 1.6 %/h in the last 6 h (24 h slope 1.12 %/h -> 106%, 6 h slope -> 130%)
    out = []
    for i in range(26 * 3, -1, -1):
        h = i / 3
        out.append({"at": now - i * 1200, "week": w_now - (1.6 * h if h <= 6 else 9.6 + 0.96 * (h - 6)), "busy": 0})
    return out
_g = gv(week_projected=131.0, burn_b=0.0, b0=0.93, lanes=1, n_lo=1)       # the governor file still carries a 6 h number: the alarm must not use it
f, _ = ev(_g, busy=0, h=hist_pw()); t = dict((r, x) for r, x, _ in f)["OVERUSE"]
assert "106%" in t and "24 h slope" in t and "131%" not in t, t
# no slope yet (a young week, short samples): no 6 h number is invented and the prior burn raises no alarm (#1384)
f, _ = ev(gv(week_reset=T0 + 160 * H, week_projected=None), busy=10, h=hist(0.5)); assert "OVERUSE" not in names(f), f
import pace as _P
assert _P.slope_projection(hist(0.5), 50.0, T0 + 160 * H, T0) == (None, "")
assert _P.slope_projection([{"at": T0 - 10 * H, "week": 40.0}, {"at": T0, "week": 50.0}], 50.0, reset, T0) == (None, "")      # 10 h of samples: no slope
print("ok #1654 slope")

# #1384: the OVERUSE alarm fired 214% at 08:36 and the line said 89% 40 min later. Cause: both came from the 6 h burn FIT (b per lane, b0 base) of whole-point
# week samples: a few passes decided b 1.43 / b0 0.03 and then b 0.12 / b0 0.25, and the projection multiplies that by ~140 h left. Since #1654 the number
# is ONE 24 h slope of the samples themselves (pace.slope_projection). The replay below uses a synthetic series of that shape (whole-point samples, bursty burn).
import math, pace as P
def series(rate_fn, start, end, step=900, w0=20.0):
    out, w, t = [], w0, start
    while t <= end:
        w += rate_fn(t) * step / H; out.append({"at": t, "week": float(math.floor(w)), "busy": 0}); t += step
    return out
RESET = T0 + 140 * H
for name, rate in (("flat", lambda t: 0.63), ("bursty", lambda t: 1.6 if int(t / H) % 6 < 2 else 0.2), ("busy hour", lambda t: 3.0 if int(t / H) % 24 == 8 else 0.4)):
    samples = series(rate, T0 - 40 * H, T0 + 30 * H)
    proj = []
    for i, h in enumerate(samples):
        p, _ = P.slope_projection(samples[:i + 1], h["week"], RESET, h["at"])
        if p is not None: proj.append(p)
    jump = max(abs(a - b) for a, b in zip(proj, proj[1:]))
    # the bound: a whole-point sample can move the slope by 1 point / 22 h, times the hours left (<= 140 h), plus the 1-point step of the week itself
    assert len(proj) > 100 and jump <= 1 + 140 / 22 + 1, (name, jump)
    assert max(proj) - min(proj) < 40, (name, min(proj), max(proj))                     # never the 214% / 89% swing of the 6 h fit
# the alarm and the governor line show the SAME number (same function, same samples), and name the same slope
sys.argv.append("--dry-run"); import runner as RN
samples = series(lambda t: 1.0, T0 - 40 * H, T0)
w_now = samples[-1]["week"]
gvn = {"week_pct": w_now, "week_reset": RESET, "need": 0.5, "n_hi": 4, "lanes": 4, "b": 0.2, "b0": 0.1, "mode": "week-only"}
gvn["week_projected"], gvn["week_slope"] = P.slope_projection(samples, w_now, RESET, T0)
fa, _ = U.evaluate(gvn, 4, samples, T0, {})
ta = dict((r, t) for r, t, _ in fa)["OVERUSE"]
assert f"{gvn['week_projected']:.0f}%" in ta and gvn["week_slope"] in ta, (gvn["week_projected"], ta)
assert f"week -> {gvn['week_projected']:.0f}% ({gvn['week_slope']}" in RN.governor_text({**gvn, "stop": False, "why": "w", "lanes": 4, "reserve": 5, "c": 94, "projected": None, "burn_b": None}), RN.governor_text(gvn)
# too few samples: no slope, and neither the alarm nor the line shows a number
short = samples[-24:]
assert P.slope_projection(short, w_now, RESET, T0) == (None, "")
fs, _ = U.evaluate({**gvn, "week_projected": None, "week_slope": None, "b0": 3.0}, 10, short, T0, {})
assert "OVERUSE" not in names(fs), fs
assert "week ->" not in RN.governor_text({**gvn, "week_projected": None, "week_slope": None, "stop": False, "why": "w", "lanes": 4, "reserve": 5, "c": 94, "projected": None, "burn_b": None})
print("ok #1384 stable projection")

# --- #2412: the pace alarm (3 h in a row above 1.5x / below 0.5x of the soft daily limit / 24) and the projection alarm (95-99 in the last two days)
_t = 1_800_000_000; _tg = 17.0 / 24                        # soft limit 17 % a day = 0.71 %/h
def _rows(rate, hours=4, step=1800): return [{"at": _t - hours * 3600 + i * step, "week": 10 + rate * i * step / 3600} for i in range(int(hours * 3600 / step) + 1)]
assert "above 1.5x" in U.pace_alarm(_rows(1.2), _t, _tg)                       # 1.2 %/h = 1.7x for 3 h
assert "below 0.5x" in U.pace_alarm(_rows(0.2), _t, _tg)
assert U.pace_alarm(_rows(0.7), _t, _tg) == "" and U.pace_alarm(_rows(1.2), _t, 0) == "" and U.pace_alarm(_rows(1.2)[-3:], _t, _tg) == ""   # on pace / no target / too few samples
_mix = _rows(1.2, 2) + [{"at": r["at"] + 2 * 3600, "week": 10 + 2.4 + 0.1 * (i * 0.5)} for i, r in enumerate(_rows(0.1, 2))]
assert U.pace_alarm(_mix, _t, _tg) == ""                                       # one calm hour breaks the run
_gp = {"week_pct": 80.0, "week_reset": _t + 86400, "need": 1.0, "n_hi": 4, "lanes": 2, "b": 0.2, "b0": 0.1, "auto": {"limit": 17.0}}
_hist = [{"at": _t - 26 * 3600 + i * 1800, "week": 70 + i * 0.2} for i in range(53)]            # about 10 points a day: lands near 90 at the reset
fp, _ = U.evaluate({**_gp, "week_pct": _hist[-1]["week"]}, 2, _hist, _t, {})
assert "PROJECTION" in [x[0] for x in fp], fp
print("ok #2412 pace + projection alarms")

# #3042 a measured forecast at or above usage_underuse_pct: no BEHIND and no slow PACE (they would advise more work while the week lands on target)
_t3 = 1_800_000_000
_h3 = [{"at": _t3 - 4 * 3600 + i * 1200, "week": 50 + 0.05 * i * 1200 / 3600, "busy": 4} for i in range(13)]     # 0.05 %/h: slow
_g3 = {"week_pct": _h3[-1]["week"], "week_reset": _t3 + 50 * 3600, "need": 0.5, "n_hi": 4, "lanes": 4, "b": 0.2, "b0": 0.1, "auto": {"limit": 24.0}}
f3, _ = U.evaluate({**_g3, "rates": {"x": 1}, "week_projected": 101.0}, 4, _h3, _t3, {})
assert not {"BEHIND", "PACE"} & {x[0] for x in f3}, f3                                 # forecast 101%: neither
f3, _ = U.evaluate({**_g3, "rates": {"x": 1}, "week_projected": 80.0}, 4, _h3, _t3, {})
assert {"BEHIND", "PACE"} <= {x[0] for x in f3}, f3                                     # forecast below underuse: both fire
f3, _ = U.evaluate({**_g3, "week_projected": 101.0}, 4, _h3, _t3, {})
assert {"BEHIND", "PACE"} <= {x[0] for x in f3}, f3                                     # no measured forecast (no rates): both fire
print("ok #3042 behind/slow pace follow the forecast")

# #3401 an alarm whose condition ended closes its journal incident (not only after 24 h of quiet), so "open incidents" is what is true now
import journal_events as _JE
_rn = __import__("pathlib").Path(tempfile.mkdtemp(prefix="runs-3401-"))
_JE.incident_open(_rn, "USAGE-IDLE|", "alarm", "alerts", "orchestrator", T0)
_JE.incident_open(_rn, "USAGE-STOPPED|", "alarm", "alerts", "orchestrator", T0)
assert [i["key"] for i in _JE.incidents_view(_rn, T0)["open"]] == ["USAGE-IDLE", "USAGE-STOPPED"]
U.resolve_ended(["IDLE", "STOPPED"], ["STOPPED"], T0 + 600, _rn)                 # IDLE ended, STOPPED still fires
assert [i["key"] for i in _JE.incidents_view(_rn, T0 + 600)["open"]] == ["USAGE-STOPPED"]
U.resolve_ended(["STOPPED"], ["STOPPED"], T0 + 1200, _rn); U.resolve_ended(None, [], T0 + 1200, _rn); U.resolve_ended(["NEVER"], [], T0 + 1200, _rn)   # nothing ended / nothing known / no incident: no change, no error
assert [i["key"] for i in _JE.incidents_view(_rn, T0 + 1200)["open"]] == ["USAGE-STOPPED"]
tk(T0 + 7 * H)                                                                    # tick keeps the rules that fire in its state file
assert isinstance(json.loads((U.RUNS / U.STATE).read_text(encoding="utf-8")).get("firing"), list)
print("ok #3401 a usage alarm whose condition ended closes its incident")

# #4171: the STALE alarm names which source stopped and what restarts it
f, _ = ev(gv(stale_since=T0 - 600, stale_why="the reader stopped (x); restart: open the panel")); assert "Cause: the reader stopped" in f[0][1] and "restart: open the panel" in f[0][1], f
import runner as _R4171
_g = {"stale_s": 1800}
import datetime as _dt
iso = lambda t: _dt.datetime.fromtimestamp(t, _dt.timezone.utc).isoformat()      # usage.json times are ISO strings
_old = {"at": iso(T0 - 7200), "checked_at": iso(T0 - 7000), "read_at": iso(T0 - 7300), "five_h_pct": 40.0}
assert "reader stopped" in _R4171.stale_why(_old, T0, _g) and "restart" in _R4171.stale_why(_old, T0, _g), "an old file: the reader stopped"
assert "reader stopped" in _R4171.stale_why(None, T0, _g), "no file: the reader stopped"
_frozen = {"at": iso(T0 - 30), "checked_at": iso(T0 - 30), "read_at": iso(T0 - 7200), "five_h_pct": 40.0}      # the 14 Dec case: checked_at moves, read_at stands still
w = _R4171.stale_why(_frozen, T0, _g); assert "reader works" in w and "source is stuck" in w and "restart" in w, w
print("ok #4171 stale_why")

# #5683: the week meter reaches 95% -> ONE message to the inspector per week window; a drop (reset) arms it again
import msg as _M5683
assert _M5683.OWNER_WAIT[0] == "NEEDS OWNER"
_r5683 = __import__("pathlib").Path(tempfile.mkdtemp(prefix="runs-5683-")); _old_runs, U.RUNS = U.RUNS, _r5683
_sent, _other, _rc = [], [], [0]
def _tk(w, now, reset_=reset):
    (_r5683 / "governor.json").write_text(json.dumps(gv(week_pct=w, week_reset=reset_)), encoding="utf-8")
    U.tick(_other.append, _other.append, now=now, send=_other.append, busy=4, hist=[], frozen=False, frozen_s=lambda a, b: 0,
           inspector=lambda t: (_sent.append(t), _rc[0])[1])
_tk(94.9, T0); assert _sent == [], _sent
_rc[0] = 1; _tk(95.0, T0 + 300); assert len(_sent) == 1, _sent                 # not delivered: asked again
_rc[0] = 0; _tk(95.0, T0 + 600); assert len(_sent) == 2, _sent
assert _sent[-1].startswith("NEEDS OWNER:") and "95%" in _sent[-1] and "97%" in _sent[-1] and "reset" in _sent[-1], _sent[-1]
_tk(96.0, T0 + 900); _tk(99.0, T0 + 10 * H); assert len(_sent) == 2, _sent        # once per window, also after the 3 h repeat time
_tk(3.0, T0 + 11 * H); assert len(_sent) == 2                                     # the reset: armed again
_tk(95.4, T0 + 12 * H); assert len(_sent) == 3 and "95%" in _sent[-1], _sent
_tk(96.0, reset + H); assert len(_sent) == 3, _sent                               # an old reading of a window that ended says nothing
U.RUNS = _old_runs
print("ok #5683 the 95% reset ask")
