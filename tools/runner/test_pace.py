"""#1337 daily pace target in the governor (no hard freeze). Run: python3 tools/runner/test_pace.py
Pace math (behind / ahead / far ahead), restart keeps the state, fewer lanes + waiting work ahead, only urgent far ahead, back behind speeds up
by itself, the owner override wins, a week on course to pass its limit alerts the owner, the pace never freezes the runner, the off switch."""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-pace-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys, json, time, re, subprocess; sys.argv.append("--dry-run")
from pathlib import Path
import pace as P
import runner as r; r.FACTORY_MAX = 100; r.CFG["auto_lanes"] = False      # #2412: this suite tests the old measured-cost / pace / override rules (auto_lanes = false)
import notes

H, D = 3600, 86400
NOW = 1_800_000_000
RESET = NOW + 3.5 * D                      # 3.5 days into the week: the target is 49 points
CFG = {"usage_pace_daily": 14, "usage_pace_far": 7, "usage_pace_limit": 100}

# --- the pace math: one place holds the target, linear over the week, a day starts at the week's own time of day
assert P.DEFAULT_DAILY == 14 and P.daily({}) == 14 and P.daily({"usage_pace_daily": 10}) == 10 and P.daily({"usage_pace_daily": "x"}) == 14
assert P.target(RESET, NOW, 14) == 49 and P.target(RESET, RESET - 7 * D, 14) == 0 and P.target(RESET, RESET - 8 * D, 14) == 0 and P.target(RESET, RESET + D, 14) == 98
assert P.day_bounds(RESET, NOW) == (RESET - 4 * D, RESET - 3 * D)   # day 4 of 7: [week_start + 3 d, + 4 d)
assert P.day_bounds(RESET, RESET - 7 * D) == (RESET - 7 * D, RESET - 6 * D) and P.day_bounds(RESET, RESET - 1) == (RESET - D, RESET)
def ev(w, prev=None, hist=(), now=NOW): return P.evaluate(w, RESET, list(hist), now, 14, 7, 100, prev)
assert ev(45)["level"] == "behind" and ev(49)["level"] == "behind"                      # on or under the target: nothing changes
assert ev(55)["level"] == "ahead" and ev(55)["diff"] == 6
assert ev(56)["level"] == "far" and ev(60)["level"] == "far"                             # 7+ points ahead
assert ev(54.7, prev={"level": "far", "week_reset": RESET})["level"] == "far" and ev(54.7)["level"] == "ahead"   # hysteresis: far ends below 0.8 x 7 = 5.6 ahead
assert ev(54.5, prev={"level": "far", "week_reset": RESET})["level"] == "ahead"
assert ev(54.7, prev={"level": "far", "week_reset": RESET - D})["level"] == "ahead"       # a state from another week does not count
assert ev(40)["level"] == "behind"
assert P.evaluate(None, RESET, [], NOW, 14)["level"] == "unknown" and P.evaluate(50, NOW - 5, [], NOW, 14)["level"] == "unknown"
assert P.evaluate(60, RESET, [], NOW, 0)["level"] == "off"                                # off switch: usage_pace_daily = 0

# --- usage.json shapes
assert P.week_of({"week_pct": 12, "week_reset": "2027-01-15T08:00:00Z"})[0] == 12
assert P.week_of({"buckets": [{"kind": "seven_day", "pct": 30, "reset": "2027-01-15T08:00:00Z"}]})[0] == 30 and P.week_of(None) == (None, None) and P.week_of({}) == (None, None)

# --- projection: the last day's burn goes on; too little history = unknown (never an alert)
hist = [{"at": NOW - (6 - i) * H, "week": 40 + i} for i in range(7)]                     # +1 point per hour
assert abs(P.projected(hist, 46, RESET, NOW) - (46 + 1 * 84)) < 1e-6
assert P.projected(hist[-1:], 46, RESET, NOW) is None and P.projected(hist[-2:], 46, RESET, NOW) is None   # 1 h of data: unknown

# --- the watchdog tick keeps the state in .runs/pace.json; a restart (new process state) reads it back: same level, same alert clock
sent, logs = [], []
rd = tempfile.mkdtemp(prefix="pace-state-")
st = P.tick(NOW, 55, RESET, [], CFG, sent.append, runs=rd, log=logs.append)
assert st["level"] == "ahead" and json.loads((Path(rd) / "pace.json").read_text())["level"] == "ahead" and any("behind" not in l and "-> ahead" in l for l in logs), logs
assert P.load(rd)["level"] == "ahead" and P.fresh(P.load(rd), NOW + 60) and not P.fresh(P.load(rd), NOW + 16 * 60)         # stale state counts for nothing
st = P.tick(NOW + 60, 57, RESET, [], CFG, sent.append, runs=rd, log=logs.append)           # a "restarted" tick: far ahead keeps going from the file
assert st["level"] == "far"
st = P.tick(NOW + 120, 54.7, RESET, [], CFG, sent.append, runs=rd, log=logs.append)       # hysteresis survives the restart: still far at 5.7 ahead
assert st["level"] == "far", st
assert sent == []                                                                          # no projection over the limit: no alert

# --- a week on course to pass its limit alerts the owner once per 12 h, also across a restart
hot = [{"at": NOW - (6 - i) * H, "week": 40 + 3 * i} for i in range(7)]                    # +3 points per hour -> 55 + 3 * 84 = way over 100
rd2 = tempfile.mkdtemp(prefix="pace-alert-"); sent2 = []
st = P.tick(NOW, 55, RESET, hot, CFG, sent2.append, runs=rd2, log=lambda m: None)
assert st["over_limit"] and len(sent2) == 1 and "PACE" in sent2[0] and "nothing is frozen" in sent2[0], sent2
P.tick(NOW + 10 * 60, 56, RESET, hot, CFG, sent2.append, runs=rd2, log=lambda m: None); assert len(sent2) == 1      # not again at once (the clock is in the file)
P.tick(NOW + 13 * H, 58, RESET, hot, CFG, sent2.append, runs=rd2, log=lambda m: None); assert len(sent2) == 2        # after 12 h: again
slow = [{"at": NOW - (6 - i) * H, "week": 40 + 0.1 * i} for i in range(7)]
calm = P.tick(NOW, 40, RESET, slow, CFG, sent2.append, runs=tempfile.mkdtemp(), log=lambda m: None); assert not calm["over_limit"] and len(sent2) == 2
bad = P.tick(NOW, 55, RESET, hot, CFG, lambda t: 1 / 0, runs=tempfile.mkdtemp(), log=lambda m: None); assert bad["level"] == "ahead"     # a failed push never raises

# --- off switch
rd3 = tempfile.mkdtemp(prefix="pace-off-"); s3 = []
assert P.tick(NOW, 60, RESET, hot, {"usage_pace_daily": 0}, s3.append, runs=rd3, log=lambda m: None)["level"] == "off" and s3 == []
G = {"lanes": 4, "stop": False, "why": "week 50%", "week_pct": 50}
off = {**P.load(rd3), "at": NOW}; assert P.apply(G, off, NOW) == G
assert P.apply(G, None, NOW) == G and P.apply(G, {"level": "far", "diff": 20, "target": 1, "far": 7, "at": NOW - 3600}, NOW) == G          # missing / stale state: no effect

# --- ahead of pace: fewer lanes (a falling share, never below 1), and non-urgent work waits
A = lambda diff: {"level": "ahead", "diff": diff, "target": 49, "far": 7, "at": NOW}
a1 = P.apply(G, A(3.5), NOW); assert a1["lanes"] == 2 and a1["rule"] == "pace ahead" and "pace ahead" in a1["why"] and not a1["stop"] and not a1.get("pace_far"), a1
assert P.apply(G, A(0.1), NOW)["lanes"] == 4 and P.apply(G, A(6.9), NOW)["lanes"] == 1 and P.apply({**G, "lanes": 1}, A(6), NOW)["lanes"] == 1 and P.apply({**G, "lanes": 0}, A(6), NOW)["lanes"] == 0
assert P.wake_factor(A(1), NOW) == 2 and P.wake_factor({**A(9), "level": "far"}, NOW) == 4 and P.wake_factor({"level": "behind", "at": NOW}, NOW) == 1 and P.wake_factor(None, NOW) == 1
assert P.wake_factor({**A(1), "at": NOW - 3600}, NOW) == 1                                  # a stale state never delays anything
# non-urgent control notes wait longer while ahead (urgent ones go at once)
nd = Path(tempfile.mkdtemp())
def pace_at(t): (Path(RUNS) / "pace.json").write_text(json.dumps({**A(1), "at": t}))      # the watchdog rewrites it every minute: always fresh
out = []
notes.note("routine one", lambda t: out.append(t) or 0, now=NOW, path=nd / "n.json", every_min=30, on=True)
pace_at(NOW + 40 * 60); assert notes.flush(lambda t: 0, now=NOW + 40 * 60, path=nd / "n.json", every_min=30, on=True) == 0          # 40 min: behind would send, ahead (x2 = 60 min) waits
pace_at(NOW + 61 * 60); assert notes.flush(lambda t: 0, now=NOW + 61 * 60, path=nd / "n.json", every_min=30, on=True) == 1
assert notes.note("OWNER answered", lambda t: out.append(t) or 0, now=NOW, path=nd / "n.json", every_min=30, on=True) == 0 and out == ["OWNER answered"]
(Path(RUNS) / "pace.json").unlink()

# --- far ahead: no new normal work; P0, express and main-red work still start; it is not a stop
# #1516: far ahead = the BRAKE (0 lanes, at most 1 h), then 1 lane for a check; the old "only urgent work" hold (pace_far) is no longer set by apply()
F = {"level": "far", "diff": 11, "target": 49, "far": 7, "at": NOW, "brake_since": NOW - 600, "brake_until": NOW - 600 + P.BRAKE_S}
fb = P.apply(G, F, NOW); assert fb["lanes"] == 0 and fb["pace_brake"] and not fb["stop"] and fb["rule"] == "pace brake" and "until" in fb["why"], fb
assert fb["pace"]["brake_until"] == F["brake_until"] and P.until_text(F["brake_until"]) in fb["why"]
assert r.floor_clamp(fb, 20) == fb                                                           # the floor does not lift the brake
_T = F["brake_until"]; fc = P.apply(G, {**F, "at": _T}, _T); assert fc["lanes"] == 1 and not fc.get("pace_brake") and not fc["stop"], fc   # the hour is over: back to 1 lane
assert P.apply({**G, "lanes": 0}, {**F, "at": _T}, _T)["lanes"] == 0
f1 = {**G, "pace_far": True}       # the runner's urgent-only hold still exists for a governor value that carries the flag
# the brake clock (evaluate): 1 h of brake, 15 min check, then a new brake while still far; ends when no longer far
e0 = ev(60); assert e0["brake_until"] == e0["at"] + P.BRAKE_S and e0["brake_since"] == e0["at"]
pv0 = {**e0, "week_reset": RESET}
e1 = P.evaluate(60, RESET, [], NOW + 1800, 14, 7, 100, pv0); assert e1["brake_since"] == e0["brake_since"], "same brake inside the hour"
e2 = P.evaluate(60, RESET, [], e0["brake_since"] + P.BRAKE_S + 60, 14, 7, 100, pv0); assert e2["brake_since"] == e0["brake_since"] and e2["brake_until"] < e2["at"]   # check window
e3 = P.evaluate(60, RESET, [], e0["brake_since"] + P.BRAKE_S + P.CHECK_S, 14, 7, 100, pv0); assert e3["brake_since"] == e3["at"], "check over, still far: brake again (it may pause again)"
e4 = P.evaluate(50, RESET, [], NOW + 1800, 14, 7, 100, pv0); assert e4["level"] != "far" and "brake_until" not in e4      # no longer far: brake gone
# slots, not only the filter: a normal run in flight + a ready P0 / main-red under far ahead -> the urgent one starts now (no wait for a free lane),
# and older normal ready work takes no slot ahead of it
ACC = "## Acceptance\n- [ ] x\n"
def iss(n, *labels): return {"number": n, "labels": list(labels), "createdAt": f"2026-11-26T10:0{n % 10}:00Z", "body": ACC, "title": f"t{n}"}
busy = iss(1, "in-progress", "P2", "pack")
pc = lambda pool, gv: [c["number"] for c, _ in r.pass_choice(pool, 0, gv["lanes"], gv, 0, lambda n: False, where=lambda n: "remote")]
assert pc([busy, iss(2, "ready-for-agent", "P0", "pack")], {**f1, "lanes": 2}) == [2], "far ahead: a ready P0 starts next to a normal run"
assert pc([busy, iss(6, "ready-for-agent", "P2", "pack"), iss(7, "ready-for-agent", "P2", "pack"), iss(8, "ready-for-agent", "main-red", "pack")], {**f1, "lanes": 2}) == [8]
assert pc([busy, iss(6, "ready-for-agent", "P2", "pack")], {**f1, "lanes": 4}) == []                 # normal work does not start far ahead
assert pc([busy, iss(6, "ready-for-agent", "P2", "pack")], {**G, "lanes": 4}) == [6]                 # without the pace it does
ch = [{"number": 1, "labels": ["ready-for-agent", "P2"]}, {"number": 2, "labels": ["P0"]}, {"number": 3, "labels": ["express"]}, {"number": 4, "labels": ["main-red", "bug"]},
      {"number": 5, "labels": ["P1", "bug"]}]
assert [c["number"] for c in r.stop_filter(ch, f1)] == [2, 3, 4], "far ahead: only P0 / express / main-red"
assert [c["number"] for c in r.stop_filter(ch, {**G, "pace_far": False})] == [1, 2, 3, 4, 5]
assert P.urgent(["P0"]) and P.urgent(["x", "express"]) and P.urgent(["main-red"]) and not P.urgent(["P1", "bug"]) and not P.urgent([])
# the real stops still work next to it (week hard stop is a separate rule, untouched)
assert r.stop_filter(ch, {**f1, "stop": True, "pct": 50, "week_pct": 98.5}) == []

# --- behind pace: nothing changes, the governor speeds up again by itself (no manual step)
assert P.apply(G, {"level": "behind", "diff": -3, "at": NOW}, NOW) == G
base = {"level": "behind", "diff": -4, "target": 20, "far": 7, "at": time.time()}
def put(st): (Path(RUNS) / "pace.json").write_text(json.dumps({**st, "at": time.time()}))
now_t = time.time()
(Path(RUNS) / "usage.json").write_text(json.dumps({"five_h_pct": None, "week_pct": 20, "at": "2027-01-01T00:00:00Z", "week_reset": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_t + 100 * H))}))
(Path(RUNS) / "governor.json").write_text(json.dumps({"lanes": 6, "stop": False, "at": now_t}))
put(base); n_behind = r.governor_pass(0, now=now_t, ready=20)["lanes"]
put({**base, "level": "ahead", "diff": 5.6}); g_ahead = r.governor_pass(0, now=now_t, ready=20)
put({**base, "level": "far", "diff": 12, "brake_until": now_t + 1800}); g_far = r.governor_pass(0, now=now_t, ready=20)
put(base); g_back = r.governor_pass(0, now=now_t, ready=20)
assert n_behind >= 4, n_behind                                                              # plenty of budget, 20 ready: several lanes
assert g_ahead["lanes"] < n_behind and g_ahead["lanes"] >= 1 and g_ahead["rule"] == "pace ahead" and not g_ahead["stop"], (n_behind, g_ahead)
assert g_far["lanes"] == 0 and g_far["pace_brake"] and not g_far["stop"] and g_far["rule"] == "pace brake", g_far     # #1516 the brake survives the floor clamp
assert r.gov_hold({**g_far, "at": now_t}, now_t)["rule"] == "pace brake" and r.gov_hold({**g_far, "at": now_t}, now_t)["resume"], "the alarm names the brake and its end"
put({**base, "level": "far", "diff": 12, "brake_until": now_t - 1}); g_chk = r.governor_pass(0, now=now_t, ready=20)
assert g_chk["lanes"] == 1 and not g_chk.get("pace_brake") and not g_chk["stop"], g_chk                       # after the hour: 1 lane
assert g_back["lanes"] == n_behind and not g_back.get("pace_brake") and "pace" not in g_back, (g_back, n_behind)    # back behind: lanes rise again, no manual step

# --- the owner's override beats the pace target
put({**base, "level": "far", "diff": 12, "brake_until": now_t + 1800})
(Path(RUNS) / "override.json").write_text(json.dumps(r.override_make("4", now_t)))
assert r.override_on(now_t) and not r.override_on(now_t + 4 * H)
(Path(RUNS) / "override.json").write_text(json.dumps(r.override_make("fast", now_t, until_reset=True)))
assert r.override_on(now_t, now_t + H) and not r.override_on(now_t + 2 * H, now_t + H)        # until_reset: ends at the week reset, same as override_apply
(Path(RUNS) / "override.json").write_text(json.dumps(r.override_make("4", now_t)))
g_ov = r.governor_pass(0, now=now_t, ready=20)
assert not g_ov.get("pace_brake") and "pace" not in g_ov and g_ov["lanes"] == min(4, int(g_ov["n_hi"])), g_ov           # override lanes 4, the pace did not cut them
(Path(RUNS) / "override.json").write_text(json.dumps(r.override_make("normal", now_t)))
assert not r.override_on(now_t)                                                             # 'normal' = no owner mode: the pace applies again
assert r.governor_pass(0, now=now_t, ready=20).get("pace_brake")
(Path(RUNS) / "override.json").unlink()

# --- the governor never freezes the runner by itself: no stop from the pace, no frozen flag, no freeze.json
for lv, d in (("ahead", 3), ("far", 30)):
    put({**base, "level": lv, "diff": d}); g = r.governor_pass(0, now=now_t, ready=20); assert not g["stop"] and g["lanes"] >= 1, g
    assert not P.apply(G, {"level": lv, "diff": d, "target": 1, "far": 7, "at": NOW}, NOW)["stop"]
assert not (Path(RUNS) / "frozen").exists() and not (Path(RUNS) / "freeze.json").exists() and not (Path(rd) / "frozen").exists()
src = Path(P.__file__).read_text(encoding="utf-8")
code = "\n".join(l.split("#")[0] for l in re.sub(r'""".*?"""', "", src, flags=re.S).splitlines())
assert not re.search(r"freeze\.|\[.stop.\]\s*=|\"stop\":\s*True|write_text\([^)]*frozen", code), "pace.py must never freeze or stop anything"
# governor_now (what the runner pass and the watchdog read) keeps the far-ahead flag
(Path(RUNS) / "governor.json").write_text(json.dumps({"lanes": 1, "stop": False, "pct": None, "week_pct": 50, "pace_far": True, "at": time.time()}))
assert r.governor_now()["pace_far"] is True and r.governor_now()["stop"] is False
(Path(RUNS) / "governor.json").write_text(json.dumps({"lanes": 2, "stop": False, "pct": None, "week_pct": 50, "at": time.time()}))
assert r.governor_now()["pace_far"] is False

# --- the temporary week watch is gone and one place holds the target
here = Path(__file__).resolve().parents[2]
tracked = subprocess.run(["git", "-C", str(here), "ls-files"], capture_output=True, text=True).stdout.split()
assert not [f for f in tracked if "week_watch" in f], "week_watch.py must not exist"
for f in ("tools/runner/watchdog.py", "tools/runner/runner.py", "tools/runner/config.toml", "tools/runner/usage_report.py"):
    assert "week_watch" not in (here / f).read_text(encoding="utf-8"), f
import usage_report; assert usage_report.DAILY_BUDGET == P.daily(r.CFG) == P.DEFAULT_DAILY      # the report reads the same config value as the pace
cfgtxt = (here / "tools/runner/config.toml").read_text(encoding="utf-8")
assert re.search(r"^usage_pace_daily = 14\b", cfgtxt, re.M) and "usage_pace_far" in cfgtxt                  # the off switch is a config line
wd = (here / "tools/runner/watchdog.py").read_text(encoding="utf-8"); assert '("pace_tick", pace_tick)' in wd
# #3778 a heavy day before the weekly reset does not count in the first day after it
_T = 1_800_000_000.0
_h = [{"at": _T - 24 * 3600 + k * 3600, "week": 60 + 3.0 * k} for k in range(12)] + [{"at": _T - 12 * 3600 + k * 3600, "week": 0.1 * k} for k in range(13)]
_p = P.projected(_h, 1.2, _T + 100 * 3600, _T)
assert _p is not None and _p < 15, _p
print("ok #1337 daily pace target")
# #1491 the night floor 0 keeps its real rule name when the pace is also ahead (the line and the alarm name the real reason)
_g0 = {"lanes": 0, "stop": False, "rule": "night floor 0 (over the week budget)", "why": "week 37%", "need": -0.3}
_o = P.apply(_g0, A(3), NOW)
assert _o["rule"] == "night floor 0 (over the week budget)" and _o["lanes"] == 0 and _o["pace"]["level"] == "ahead" and "pace ahead" in _o["why"], _o
assert P.apply({**_g0, "rule": "week pace", "lanes": 4}, A(3), NOW)["rule"] == "pace ahead"      # any other rule: unchanged
print("ok #1491 pace keeps the night rule")
# #1306 pace figures say how much of the burn is the system's own: the alert text and the governor line carry the split sentence
_sp = "Split of the last 24 h (10.0 week points): system 6.0 (60%), owner's other sessions on this PC 2.0 (20%), outside this PC or not recorded 2.0 (20%, at least)"
_st = {**A(3), "split": _sp}
assert _sp in P.apply({"lanes": 4, "why": "x"}, _st, NOW)["why"] and _sp not in P.apply({"lanes": 4, "why": "x"}, A(3), NOW)["why"]
_over = {"level": "ahead", "diff": 3, "projected": 120, "limit": 100, "week_pct": 50, "daily": 14, "over_limit": True, "split": _sp}
assert _sp in P.alert_text(_over) and "outside this PC" not in P.alert_text({k: v for k, v in _over.items() if k != "split"})
_runs = tempfile.mkdtemp(prefix="pace-split-"); _sent = []
_s = P.tick(NOW, 80.0, NOW + 3 * 86400, [], {"usage_pace_daily": 14}, _sent.append, runs=_runs, split=_sp)
assert _s.get("split") == _sp and json.loads((Path(_runs) / "pace.json").read_text())["split"] == _sp
print("ok #1306 pace split")

# ---- #2005 the verdict: ONE command (`python3 tools/runner/pace.py verdict`), plain words, under 15 lines; reads the numbers that exist (governor.json, usage hist, credit_pace, gh cache, stats)
from datetime import date, datetime, time as dtime
VT, VTODAY = datetime.combine(date(2026, 12, 4), dtime(12)).timestamp(), date(2026, 12, 4)
VRESET = VT + 3.5 * D
def vruns(week=50, busy=3, spent24=7.0, merged=6):
    r = Path(tempfile.mkdtemp(prefix="pace-verdict-"))
    (r / "governor.json").write_text(json.dumps({"lanes": 4, "ready": 2, "week_pct": week, "week_reset": VRESET}), encoding="utf-8")
    (r / "usage_hist.jsonl").write_text("\n".join(json.dumps({"at": VT - 24 * H + k * H, "week": week - 14 + 14 * k / 24, "busy": busy}) for k in range(25)), encoding="utf-8")
    (r / "stats.jsonl").write_text("\n".join(json.dumps({"event": "merged", "issue": n, "ts": VT - (n % 20) * H - 60}) for n in range(1, merged + 1))
                                   + "\n" + json.dumps({"event": "merged", "issue": 99, "ts": VT - 3 * D}), encoding="utf-8")
    (r / "credit_review_ledger.jsonl").write_text(json.dumps({"ts": VT - 100, "status": "ok", "cost_usd": spent24}), encoding="utf-8")
    return r
VCACHE = {"open": [{"number": n, "labels": [{"name": "ready-for-agent"}]} for n in range(10)], "open_prs": 3}
VCFG = {"usage_pace_daily": 14, "usage_pace_limit": 100, "credit_review": {"credit_day": 29, "credit_monthly_usd": 200, "console_balance_usd": 201.18,
        "console_month_spend_usd": 28.03, "console_note_date": "2026-12-04"}}
def verdict(r, cfg=VCFG): return P.verdict(r, cfg, now=VT, today=VTODAY, cache=VCACHE)
v = verdict(vruns()); vl = v.splitlines()
assert 0 < len(vl) < 15, v
assert vl[0].startswith("Verdict: ON TRACK"), v                                        # week on course (~99% < 100) and credit spent as needed (7.0 >= 6.88)
for needle in ("Week: 50%", "target 49%", "Lanes: 4", "3 busy", "2 ready", "Credit: 164.97 USD", "29", "6.60 USD/day", "7.00 USD", "10 open issues", "3 open PRs", "merged", "Finish"):
    assert needle in v, (needle, v)
assert "Finish by the end date: YES" in v, v
assert "limit headroom" in v or "console" in v, v
# week on course past the limit: NO, with the change to make
vo = P.verdict(vruns(week=70), VCFG, now=VT, today=VTODAY, cache=VCACHE); assert vo.splitlines()[0].startswith("Verdict: NEEDS ACTION") and "Finish by the end date: NO" in vo and "change:" in vo.lower(), vo
# credit behind (nothing spent in 24 h): NO, says how much more per day
vb = P.verdict(vruns(spent24=0.0), VCFG, now=VT, today=VTODAY, cache=VCACHE); assert "Verdict: NEEDS ACTION" in vb and "Finish by the end date: NO" in vb and "6.88" in vb, vb
# the renewal day and the monthly amount come from the config (one place), not from the verdict code
vc = P.verdict(vruns(), {**VCFG, "credit_review": {"credit_day": 15, "credit_monthly_usd": 100}}, now=VT, today=VTODAY, cache=VCACHE); assert "2026-12-15" in vc and "93.00 USD" in vc, vc
# missing files / no gh cache: still plain words, never a traceback
ve = P.verdict(Path(tempfile.mkdtemp(prefix="pace-empty-")), {}, now=VT, today=VTODAY, cache=None); assert ve.startswith("Verdict:") and len(ve.splitlines()) < 15, ve
# the command exists and the inspector doc names it
_p = subprocess.run([sys.executable, P.__file__, "verdict"], capture_output=True, text=True, timeout=60, env={**os.environ, "RUNNER_RUNS": str(vruns())})
assert _p.returncode == 0 and _p.stdout.startswith("Verdict:") and len(_p.stdout.splitlines()) < 15, (_p.stdout, _p.stderr)
assert subprocess.run([sys.executable, P.__file__], capture_output=True, text=True, timeout=60).returncode == 2           # bare run says how to use it, not silence
assert "pace.py verdict" in (Path(P.__file__).resolve().parents[2] / "docs/agents/flow-observer.md").read_text(encoding="utf-8")
print("ok #2005 verdict")
