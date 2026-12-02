"""#710 usage alarms: each rule fires once on fakes, repeats only after 3 h, nothing fires on an on-pace series.
Run: python3 tools/runner/test_usage_alarms.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import json, sys
import usage_alarms as U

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
# OVERUSE: 10 busy lanes -> 50 + 2.1*50 = 155
f, _ = ev(gv(), busy=10, h=hist(0.5)); assert "OVERUSE" in names(f) and "155%" in dict((r, t) for r, t, _ in f)["OVERUSE"]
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
def tk(now): return U.tick(tell=snd, send=snd, now=now, hist=hist(0.5, now), live=(0, 0, 0))   # fresh samples every time
a = tk(T0); assert len(a) == 1 and len(sent_msgs) == 2 and a[0].startswith("UNDERUSE"), a
assert U.line() == " · ALARM: UNDERUSE", U.line()
assert tk(T0 + 2 * H) == []
assert len(tk(T0 + 3 * H + 5)) == 1
(R / "governor.json").write_text(json.dumps(gv(week_pct=53.0)), encoding="utf-8")
tk(T0 + 3 * H + 10); assert U.line() == "", U.line()
print("usage_alarms ok")

# #1116: OVERUSE uses the governor's week_projected (measured burn) and names it; prior only with a "prior" note
f, _ = ev(gv(week_pct=7.0, b0=0.5, week_projected=40.0, burn_b=0.0), busy=4); assert "OVERUSE" not in names(f), f   # 4 busy lanes, measured burn: no false alarm
f, _ = ev(gv(week_projected=212.0, b0=1.22, burn_b=0.0), busy=4); t = dict((r, t) for r, t, _ in f)["OVERUSE"]
assert "212%" in t and "measured burn" in t, t
f, _ = ev(gv(), busy=10, h=hist(0.5)); assert "prior burn" in dict((r, t) for r, t, _ in f)["OVERUSE"]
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
for _kw in (dict(g=gv(n_hi=1), busy=4, h=hist(0.5), rule="UNDERUSE"), dict(g=gv(), busy=10, h=hist(0.5), rule="OVERUSE"),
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
# no slope yet (a young week, short samples): no 6 h number is invented; the prior is used and says so
f, _ = ev(gv(week_reset=T0 + 160 * H, week_projected=None), busy=10, h=hist(0.5)); assert "prior burn" in dict((r, t) for r, t, _ in f)["OVERUSE"]
import pace as _P
assert _P.slope_projection(hist(0.5), 50.0, T0 + 160 * H, T0) == (None, "")
assert _P.slope_projection([{"at": T0 - 10 * H, "week": 40.0}, {"at": T0, "week": 50.0}], 50.0, reset, T0) == (None, "")      # 10 h of samples: no slope
print("ok #1654 slope")
