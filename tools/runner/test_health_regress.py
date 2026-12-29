"""#1224 System health build 3 (H9, H10 of docs/design/1068-system-health.md): live drift + cause, post-merge step change matched to PRs.
Synthetic hourly series (rollup rows) and PR fixtures. Run: python3 tools/runner/test_health_regress.py"""
import json, os, tempfile, time
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
from pathlib import Path
import health_regress as HR

HR_, DAY = 3600, 86400
NOW = 1_800_000_000 - 1_800_000_000 % DAY + 40 * DAY + 5 * HR_ + 20 * 60      # 05:20, so hour H = 05:00 and the last complete hour starts 04:00
H = NOW - NOW % HR_

def series(f, hours=10 * 24, id="F2"):
    """Hourly rollup rows for `hours` complete hours before H; f(i) = value of the hour i hours ago (i = 1 is the last complete hour)."""
    return [{"hour": H - i * HR_, "id": id, "p50": float(f(i)), "p95": float(f(i)), "min": 0, "max": 0, "n": 12} for i in range(hours, 0, -1)]

def noisy(i): return 100 + (i % 3) - 1            # 99, 100, 101: MAD about 1

# ---------- helpers ----------
assert HR.mad([1, 2, 3, 4, 100]) == 1.0
assert HR.worse_by("low", 130, 100) == 30 and HR.worse_by("high", 70, 100) == 30 and HR.worse_by("low", 70, 100) == -30

# ---------- H9: live drift ----------
flat = series(noisy)
assert HR.drift(flat, "F2", "low", NOW) is None, "a flat series never drifts"
step = series(lambda i: 150 if i <= 6 else noisy(i))                     # +50% for the last 6 hours
d = HR.drift(step, "F2", "low", NOW)
assert d and d["id"] == "F2" and d["cur6"] > 140 and 98 <= d["base_roll"] <= 102, d
spike = series(lambda i: 400 if i == 1 else noisy(i))                    # ONE bad hour: no alarm (2-hour rule)
assert HR.drift(spike, "F2", "low", NOW) is None, "a spike is not a drift"
spike2 = series(lambda i: 400 if i in (1, 2) else noisy(i))              # two hours but the 6 h median is still normal: not a drift
assert HR.drift(spike2, "F2", "low", NOW) is None
slow = series(lambda i: 100 + max(0, 36 - i) * 1.5 if i <= 36 else noisy(i))   # a ramp of 1.5 per hour over 36 hours
assert HR.drift(slow, "F2", "low", NOW), "a slow drift is found once it passes the threshold"
small = series(lambda i: 110 if i <= 6 else noisy(i))                    # +10%: under 25%
assert HR.drift(small, "F2", "low", NOW) is None
better = series(lambda i: 50 if i <= 6 else noisy(i))                    # better, not worse
assert HR.drift(better, "F2", "low", NOW) is None
down = series(lambda i: 50 if i <= 6 else noisy(i), id="T1")             # 'high' = lower is worse
assert HR.drift(down, "T1", "high", NOW)
assert HR.drift(series(lambda i: 150 if i <= 6 else noisy(i), hours=12), "F2", "low", NOW) is None, "under 24 h of history = no judgement"
# the same hour of the last days is a second baseline: normal for this hour of day (busy at 04:00 every day) -> not a drift
busy = series(lambda i: 150 if (H - i * HR_) % DAY in (3 * HR_, 4 * HR_, 2 * HR_, HR_, 0, 23 * HR_) else noisy(i))
assert HR.drift(busy, "F2", "low", NOW) is None, "worse than the rolling median but normal for this hour of day"
# a big MAD widens the band: a noisy metric needs a bigger step
wild = series(lambda i: 100 + (60 if i % 2 else -60))
assert HR.drift(wild, "F2", "low", NOW) is None

# #2162: C4 (minutes in critical, 24 h) has a zero baseline, so any tick was a "drift"; a rise up to its red line (10 min) is no regression
def c4(mins, hours=30): return series(lambda i: mins if i <= hours else 0, id="C4")
for mins in (5, 10):
    assert HR.drift(c4(mins), "C4", "low", NOW) is None, f"{mins} min in critical is under the red line"
    assert HR.step_change(c4(mins, 4), "C4", "low", NOW) is None, f"{mins} min: no step either"
assert HR.drift(c4(15), "C4", "low", NOW), "above the red line is still a drift"
assert HR.step_change(c4(15, 4), "C4", "low", NOW), "and still a step"

# ---------- H9: the cause (first match wins) ----------
prs = [{"number": 77, "ts": H - 3 * HR_, "paths": ["tools/runner/runner.py", "tools/runner/test_runner.py"], "labels": []}]
assert HR.drift_cause("F2", {"now": NOW, "prs": prs}) == "PR #77"
assert HR.drift_cause("I1", {"now": NOW, "prs": prs}).startswith("PR") is False, "runner.py does not map to I1"
assert HR.drift_cause("F2", {"now": NOW, "prs": prs, "config_changes": [{"ts": H - HR_, "key": "max_core"}]}) == "PR #77", "a PR beats a config change"
assert HR.drift_cause("F2", {"now": NOW, "prs": [], "config_changes": [{"ts": H - 2 * HR_, "key": "max_core"}]}) == "config: max_core changed"
assert HR.drift_cause("F2", {"now": NOW, "prs": [], "config_changes": [{"ts": H - 2 * DAY, "key": "max_core"}]}) == "unknown", "an old config change does not count"
assert HR.drift_cause("F2", {"now": NOW, "outside": ["budget"]}) == "outside: budget"
assert HR.drift_cause("F2", {"now": NOW, "outside": ["plan", "model mix"]}) == "outside: plan"
assert HR.drift_cause("F2", {"now": NOW, "outside": [], "load": True}) == "load"
assert HR.drift_cause("F2", {"now": NOW}) == "unknown"
assert HR.drift_cause("F2", {"now": NOW, "prs": [{"number": 1, "ts": H - 5 * DAY, "paths": ["tools/runner/runner.py"]}]}) == "unknown", "a PR outside the window"
assert HR.drift_cause("F2", {"now": NOW, "prs": [{"number": 2, "ts": H - HR_, "paths": ["oren2/talents.js"]}]}) == "unknown", "game PRs are not infra suspects"

# #3522: a PR merged after the metric was already worse is not the cause
def rise(start): return series(lambda i: 150 if H - i * HR_ >= start else noisy(i))
late = [{"number": 88, "ts": H - 3 * HR_ + 600, "paths": ["tools/runner/runner.py"]}]
assert HR.drift_cause("F2", {"now": NOW, "prs": late, "rows": rise(H - 10 * HR_), "dir": "low"}) == "unknown", "rise started 10 h ago, before the merge"
assert HR.drift_cause("F2", {"now": NOW, "prs": late, "rows": rise(H - 3 * HR_ + 600 - 600 % HR_ + HR_), "dir": "low"}) == "PR #88", "merge just before the rise"
assert HR.drift_cause("F2", {"now": NOW, "prs": late, "rows": rise(H - 10 * HR_), "dir": "low", "config_changes": [{"ts": H - HR_, "key": "max_core"}]}) == "config: max_core changed", "next cause in order"
st_prs = [{"number": 99, "ts": H - 2 * HR_, "paths": ["tools/runner/runner.py"]}]
assert HR.drift_cause("F2", {"now": NOW, "prs": st_prs, "before": H - 5 * HR_}) == "unknown", "step: PR merged after the change point"
assert HR.drift_cause("F2", {"now": NOW, "prs": st_prs, "before": H - 2 * HR_}) == "PR #99"

# config changes are tracked from a snapshot of the governor inputs
st = {}
assert HR.track_config(st, {"max_core": 5, "express_lanes": 1, "unrelated": 1}, NOW) == []
assert HR.track_config(st, {"max_core": 5, "express_lanes": 1, "unrelated": 2}, NOW + 60) == [], "only the governor inputs count"
ch = HR.track_config(st, {"max_core": 6, "express_lanes": 1}, NOW + 120)
assert [c["key"] for c in ch] == ["max_core"] and ch[0]["ts"] == NOW + 120
assert HR.track_config(st, {"max_core": 6, "express_lanes": 1}, NOW + 180)[0]["key"] == "max_core", "kept for the window"
assert HR.track_config(st, {"max_core": 6, "express_lanes": 1}, NOW + 3 * DAY) == [], "and dropped after it"

# #1224 review: config.toml is read FRESH each tick and hashed; an edit is seen with no .py change (runner.CFG is never used)
with tempfile.TemporaryDirectory() as td:
    cf = Path(td) / "config.toml"
    cf.write_text("max_core = 2\nexpress_lanes = 1\n", encoding="utf-8")
    st, t0 = {}, NOW
    sha, conf = HR.read_config(cf)
    assert sha and conf["max_core"] == 2
    assert HR.track_config(st, conf, t0, sha=sha) == [] and st["cfg_sha"] == sha
    cf.write_text("max_core = 3\nexpress_lanes = 1\n", encoding="utf-8")       # the owner edits max_core; no tools/runner/*.py changes
    sha2, conf = HR.read_config(cf)
    ch = HR.track_config(st, conf, t0 + 60, sha=sha2)
    assert [c["key"] for c in ch] == ["max_core"], ch
    assert HR.drift_cause("F2", {"now": t0 + 120, "prs": [], "config_changes": ch}) == "config: max_core changed"
    st2 = {}
    cf.write_text("max_core = 3\nexpress_lanes = 1\nnote = 'a'\n", encoding="utf-8")
    sha_a, conf_a = HR.read_config(cf)
    HR.track_config(st2, conf_a, t0, sha=sha_a)
    cf.write_text("max_core = 3\nexpress_lanes = 1\nnote = 'b'\n", encoding="utf-8")   # a non-governor key moved: the hash still counts
    sha3, conf = HR.read_config(cf)
    ch = HR.track_config(st2, conf, t0 + 60, sha=sha3)
    assert [c["key"] for c in ch] == ["config.toml"], ch
    assert HR.drift_cause("F2", {"now": t0 + 120, "config_changes": ch}) == "config.toml changed"
    assert HR.track_config(st2, conf, t0 + 120, sha=sha3) == ch, "same hash = no new change"
    assert HR.read_config(Path(td) / "missing.toml") == (None, {})
    # #1837: the owner's config.local.toml wins (read via localcfg), and an edit of it alone is a change too
    st3 = {}
    sha_b, conf = HR.read_config(cf)
    HR.track_config(st3, conf, t0, sha=sha_b)
    (Path(td) / "config.local.toml").write_text("max_core = 5\n", encoding="utf-8")
    sha_l, conf = HR.read_config(cf)
    assert conf["max_core"] == 5 and conf["express_lanes"] == 1 and sha_l != sha_b, conf
    assert [c["key"] for c in HR.track_config(st3, conf, t0 + 60, sha=sha_l)] == ["max_core"]
    (Path(td) / "config.local.toml").write_text("max_core = [\n", encoding="utf-8")      # broken local file = ignored, config.toml alone
    assert HR.read_config(cf)[1]["max_core"] == 3

# outside signals
ev = []
for i in range(30):                                   # 24 h before: all sonnet; last 6 h: all opus
    ev.append({"ts": NOW - 20 * HR_ - i * 600, "issue": i, "event": "start", "model": "sonnet"})
for i in range(8):
    ev.append({"ts": NOW - 3 * HR_ + i * 60, "issue": 100 + i, "event": "start", "model": "opus"})
assert HR.model_mix_changed(ev, NOW)
assert not HR.model_mix_changed([e for e in ev if e["model"] == "sonnet"], NOW)
assert HR.outside_signals({"budget_prev": "normal", "budget": "slow"}, ev, NOW) == ["budget", "model mix"]
assert HR.outside_signals({"budget_prev": "normal", "budget": "normal", "plan_changed": True}, [], NOW) == ["plan"]
assert HR.outside_signals({}, [], NOW) == []

# model speed: a model got slower while the PR size stayed the same
sp = []
for k in range(4):
    sp += [{"ts": NOW - 20 * HR_ + k, "issue": 200 + k, "event": "start", "model": "sonnet"}, {"ts": NOW - 20 * HR_ + 1200 + k, "issue": 200 + k, "event": "worker_done", "model": "sonnet"},
           {"ts": NOW - 19 * HR_ + k, "issue": 200 + k, "event": "merged", "lines": 40, "files": 2}]
    sp += [{"ts": NOW - 3 * HR_ + k, "issue": 300 + k, "event": "start", "model": "sonnet"}, {"ts": NOW - 3 * HR_ + 3000 + k, "issue": 300 + k, "event": "worker_done", "model": "sonnet"},
           {"ts": NOW - 2 * HR_ + k, "issue": 300 + k, "event": "merged", "lines": 40, "files": 2}]
assert HR.model_speed_up(sp, NOW), "same size, 2.5x slower"
assert not HR.model_speed_up([dict(e, lines=400) if e["event"] == "merged" and e["issue"] >= 300 else e for e in sp], NOW), "bigger PRs explain it: not claimed"
assert "model speed" in HR.outside_signals({}, sp, NOW)

# ---------- H9: the run (neutral issue, no A mapped, cap, no alarm) ----------
d = Path(tempfile.mkdtemp(prefix="hd-"))
filed = []
def filer(key, title, body, express): filed.append((key, title, express)); return ("created", 900 + len(filed))
ms = {"F2": {"c": "y", "v": 150.0, "since": 0}}      # #4037: yellow (a drift on a green metric files nothing)
st = {}
prs_before = [dict(prs[0], ts=H - 7 * HR_)]                # merged before the rise (#3522)
out = HR.run(d, ms, st, NOW, rows=step, prs=prs_before, ctx={}, filer=filer, dirs={"F2": "low"})
assert [f[0] for f in filed] == ["F2"] and filed[0][1].startswith("Health regression: F2") and filed[0][2] is False, filed
assert "PR #77" in json.dumps(out) or any("PR #77" in str(v) for v in out.values()), out
HR.run(d, ms, st, NOW + 300, rows=step, prs=prs, ctx={}, filer=filer, dirs={"F2": "low"})
assert len(filed) == 1, "once per hour (gate) and once per metric per day"
HR.run(d, ms, st, NOW + HR_ + 300, rows=step, prs=prs, ctx={}, filer=filer, dirs={"F2": "low"})
assert len(filed) == 1, "the same metric is not filed again within 24 h"
ms2 = {"F2": {"c": "r", "v": 150.0, "since": NOW - HR_}}
filed.clear(); st = {}
HR.run(d, ms2, st, NOW, rows=step, prs=prs, ctx={}, filer=filer, dirs={"F2": "low"}, acts={"F2"})
assert filed == [], "a red metric that has an A action goes through the ladder: no second issue"
filed.clear(); st = {}
HR.run(d, ms2, st, NOW, rows=step, prs=prs, ctx={}, filer=filer, dirs={"F2": "low"}, acts=set())
assert filed and filed[0][2] is True, "red and no A: the issue is express"
# the cap: 3 new issues a day
many = []
for k in range(5):
    many += series(lambda i: 150 if i <= 6 else noisy(i), id=f"F{k + 1}")
filed.clear(); st = {}
HR.run(d, {f"F{k + 1}": {"c": "y", "v": 1, "since": 0} for k in range(5)}, st, NOW, rows=many, prs=[], ctx={}, filer=filer, dirs={f"F{k + 1}": "low" for k in range(5)})
assert len(filed) == 3, "at most 3 new health issues a day"

# C5 (usage alarms, #710) has its own alarm path: no regression issue for a drift or a step (#3027); other CAPACITY metrics still get one
cap_ids = {i: sp["dir"] for i, sp in HR.H.SPECS.items() if sp["group"] == "CAPACITY"}
assert "C5" in cap_ids and len(cap_ids) > 1, cap_ids
other = next(i for i, dr in cap_ids.items() if i != "C5" and dr == "low")
def capsteps(k):                                                       # 4 bad hours, then one more per check (as sr / sr2 below)
    rows = [r for i in ("C5", other) for r in series(lambda j: 150 if j <= 4 else noisy(j), id=i)]
    return rows + [{"hour": H + n * HR_, "id": i, "p50": 150.0, "p95": 150.0, "min": 0, "max": 0, "n": 12} for i in ("C5", other) for n in range(k)]
PR1 = [{"number": 1, "ts": H - 3 * HR_, "paths": ["tools/runner/runner.py"], "labels": []}]
dirs_c = {"C5": cap_ids["C5"], other: cap_ids[other]}
ramp = [r for i in ("C5", other) for r in series(lambda j: 100 + max(0, 36 - j) * 1.5 if j <= 36 else noisy(j), id=i)]     # a slow ramp: a drift, no step
def run_cap(rows_at, **kw):
    """Two hourly checks (a step needs 2 confirmations) over rows_at(k); -> the filed (id, title) pairs."""
    dc = Path(tempfile.mkdtemp(prefix="hd-")); filed.clear(); st = {}
    for k in (0, 1):
        HR.run(dc, {i: {"c": "y", "v": 1, "since": 0} for i in dirs_c}, st, NOW + k * HR_, rows=rows_at(k), prs=PR1, ctx={}, filer=filer, acts=set(), **kw)
    return [(f[0], f[1]) for f in filed]
for kind, rows_at, kw in (("drift", lambda k: ramp, {"dirs": dirs_c}), ("step", capsteps, {"dirs": dirs_c, "step_only": True}),
                          ("default dirs", capsteps, {})):                   # no `dirs` = the real CAPACITY set: C5 must not be in it
    got = run_cap(rows_at, **kw)
    want = "(drift)" if kind == "drift" else "(step)"
    assert [t for i, t in got if i == other and t.endswith(want)], f"{kind}: other CAPACITY metrics still file a {want} issue: {got}"
    assert "C5" not in [i for i, t in got], f"{kind}: C5 must never file a regression issue (own alarm path, #710): {got}"

# #4037: a drift on a GREEN metric files nothing and reopens nothing (4 of the week's reopens had a green reading); yellow still files
for colour, want in (("g", 0), ("y", 1)):
    dg = Path(tempfile.mkdtemp(prefix="hd-")); filed.clear()
    drift_out = HR.run(dg, {other: {"c": colour, "v": 1, "since": 0}}, {}, NOW, rows=ramp, prs=PR1, ctx={}, filer=filer, acts=set(), dirs={other: cap_ids[other]})
    assert other in drift_out["drift"], drift_out
    assert drift_out["filed"] == [other] * want, drift_out
    assert len(filed) == want and all(f[1].endswith("(drift)") for f in filed), (colour, filed)
# #1879: a STEP on a GREEN metric files nothing and calls no filer; yellow still files once
for colour, want in (("g", 0), ("y", 1)):
    ds = Path(tempfile.mkdtemp(prefix="hd-")); filed.clear(); sts = {}
    for k in (0, 1):
        step_out = HR.run(ds, {other: {"c": colour, "v": 1, "since": 0}}, sts, NOW + k * HR_, rows=capsteps(k), prs=PR1, ctx={}, filer=filer, acts=set(), dirs={other: cap_ids[other]}, step_only=True)
    assert other in step_out["steps"], step_out
    assert step_out["filed"] == [other] * want, step_out
    assert len(filed) == want and all(f[1].endswith("(step)") for f in filed), (colour, filed)
    if not want:
        assert sts["regress"]["filed"] == {} and sts["regress"]["issues"] == [], sts
# #4037: a filer that says `wait` (a closed issue still inside its metric window) is not recorded as filed: the next hour tries again
dw = Path(tempfile.mkdtemp(prefix="hd-")); stw = {}; waits = []
def filer_wait(key, title, body, express): waits.append(key); return ("wait", 5)
for k in (0, 1):
    ow = HR.run(dw, {other: {"c": "y", "v": 1, "since": 0}}, stw, NOW + k * HR_, rows=ramp, prs=PR1, ctx={}, filer=filer_wait, acts=set(), dirs={other: cap_ids[other]})
assert waits and ow["filed"] == [] and not stw["regress"].get("filed") and not stw["regress"].get("issues"), (waits, ow, stw)

# ---------- H10: step change ----------
def stepseries(i_step, level=150, id="F2"): return series(lambda i: level if i <= i_step else noisy(i), id=id)
s = HR.step_change(stepseries(4), "F2", "low", NOW)
assert s and s["t"] == H - 4 * HR_ and s["before"] < 102 and s["after"] > 140, s
assert HR.step_change(flat, "F2", "low", NOW) is None
assert HR.step_change(series(lambda i: 400 if i == 1 else noisy(i)), "F2", "low", NOW) is None, "one hour after t is not enough history"
assert HR.step_change(stepseries(4, level=50), "F2", "low", NOW) is None, "better is not a regression"
assert HR.step_change(stepseries(4, level=110), "F2", "low", NOW) is None, "under 25%"
assert HR.step_change(series(lambda i: 150 if i <= 4 else noisy(i), hours=20), "F2", "low", NOW) is None, "needs >= 24 h of rollup"
# two consecutive hourly checks
st = {}
assert HR.confirm_step(st, "F2", s, NOW) is None, "first sighting only waits"
st = {}
HR.confirm_step(st, "F2", s, NOW)
assert HR.confirm_step(st, "F2", s, NOW + HR_)["t"] == s["t"], "same change point on the next check = confirmed"
st = {}
HR.confirm_step(st, "F2", s, NOW)
assert HR.confirm_step(st, "F2", None, NOW + HR_) is None and "F2" not in st.get("step_pending", {}), "a vanished step clears"
assert HR.confirm_step(st, "F2", s, NOW + 5 * HR_) is None, "a late repeat starts again"

# PR matching
t = H - 4 * HR_
P = lambda n, dt, *paths, labels=(): {"number": n, "ts": t + dt, "paths": list(paths), "labels": list(labels)}
m = HR.match_prs("F2", t, [P(1, 0, "tools/runner/runner.py"), P(2, 10 * 60, "tools/runner/health.py"), P(3, -3 * HR_, "tools/runner/runner.py"), P(4, 0, "oren2/x.js")])
assert m["single"]["number"] == 1 and [p["number"] for p in m["suspects"]] == [1] and [p["number"] for p in m["others"]] == [2], m
m = HR.match_prs("F2", t, [P(1, 0, "tools/runner/runner.py"), P(2, 600, "tools/runner/lanes.py")])
assert m["single"] is None and [p["number"] for p in m["suspects"]] == [1, 2], "several equally relevant: no single suspect, blame none"
m = HR.match_prs("F2", t, [P(5, 0, "tools/runner/health.py")])
assert m["single"] is None and m["suspects"] == [] and [p["number"] for p in m["others"]] == [5], "no relevant PR: listed, not blamed"
assert HR.match_prs("F2", t, [])["suspects"] == []
assert HR.match_prs("F2", t, [P(6, HR_, "tools/runner/runner.py")])["suspects"] == [], "after t + 30 min is outside the window"
assert HR.match_prs("F2", t, [P(7, -HR_, "tools/runner/runner.py")])["single"]["number"] == 7, "t - 1 h is inside"
assert HR.match_prs("C4", t, [P(8, 0, "tools/runner/ghcache.py")])["single"]["number"] == 8, "ghcache maps to C4"
assert HR.match_prs("I1", t, [P(9, 0, "tools/runner/watchdog.py")])["single"]["number"] == 9
assert HR.match_prs("Q2", t, [P(10, 0, "tools/runner/merge.py")])["single"]["number"] == 10
# the run files a neutral issue with the suspects; express only when red; blame none with several
d = Path(tempfile.mkdtemp(prefix="hd-"))
sr = stepseries(4)
filed.clear(); st = {}
HR.run(d, {"F2": {"c": "y", "v": 150, "since": 0}}, st, NOW, rows=sr, prs=[P(1, 0, "tools/runner/runner.py")], ctx={}, filer=filer, dirs={"F2": "low"}, step_only=True)
assert filed == [], "the first sighting only waits (2 consecutive hourly checks)"
bodies = []
def filer2(key, title, body, express): bodies.append((key, title, body, express)); return ("created", 950)
sr2 = sr + [{"hour": H, "id": "F2", "p50": 150.0, "p95": 150.0, "min": 0, "max": 0, "n": 12}]      # the next hour has passed
HR.run(d, {"F2": {"c": "y", "v": 150, "since": 0}}, st, NOW + HR_, rows=sr2, prs=[P(1, 0, "tools/runner/runner.py"), P(2, 60, "tools/runner/lanes.py")], ctx={}, filer=filer2, dirs={"F2": "low"}, step_only=True)
assert len(bodies) == 1 and "#1" in bodies[0][2] and "#2" in bodies[0][2] and "no single suspect" in bodies[0][2] and bodies[0][3] is False, bodies

# #4898: the body carries the metric's hourly numbers (a cloud worker has no .runs/), newest first, only this metric, under 6000 characters
def filed_body(rows, id="F2"):
    got = []
    HR.run(Path(tempfile.mkdtemp(prefix="hd-")), {id: {"c": "y", "v": 150.0, "since": 0}}, {}, NOW, rows=rows, prs=[], ctx={},
           filer=lambda key, title, body, express: (got.append(body), ("created", 1))[1], dirs={id: "low"})
    assert len(got) == 1, got
    return got[0]
other_metric = series(lambda i: 777777, id="F3")                         # a second metric in the same rollup: never in F2's table
b = filed_body(step + other_metric)
assert "Evidence (hourly, UTC)" in b, b
tbl = [l for l in b.splitlines() if l.startswith("| 20")]
hrs = lambda k: time.strftime("%Y-%m-%d %H:%M", time.gmtime(H - k * HR_))
assert len(tbl) == 48, len(tbl)
assert tbl[0].startswith(f"| {hrs(1)} |") and tbl[-1].startswith(f"| {hrs(48)} |"), (tbl[0], tbl[-1])   # newest first, the last 48 hours
assert tbl[0] == f"| {hrs(1)} | 150 | 0 | 12 |" and tbl[10] == f"| {hrs(11)} | 101 | 0 | 12 |", tbl[:11]   # hour, p50, max, n
assert "777777" not in b, "only the filed metric's rows"
assert ".runs/health/rollup.jsonl (local, never on GitHub)" not in b and "Evidence: the table above (more detail: .runs/health on the PC)" in b, b
longrows = series(lambda i: 150.123456789123 + i if i <= 6 else 100.987654321987 + i % 3, hours=10 * 24)
for r in longrows: r["max"], r["n"] = 123456789.123456789, 987654321
lb = filed_body(longrows)
lt = [l for l in lb.splitlines() if l.startswith("| 20")]
assert len(lb) < 6000 and lt and lt[0].startswith(f"| {hrs(1)} |"), (len(lb), lt[:1])   # long numbers: still under 6000
assert len(lb) + 250 < 6000, "room for the Acceptance block file_express adds on create"
assert "| 123456789 | 987654321 |" in lb and "e+" not in lb, "#4870: large numbers read as plain integers, not 1.23457e+08"
_cap = HR.BODY_MAX; HR.BODY_MAX = 2000                                   # #4870: a body really over the limit: the oldest rows are cut first
try:
    cb = filed_body(longrows); ct = [l for l in cb.splitlines() if l.startswith("| 20")]
    assert len(cb) < 2000 and 0 < len(ct) < 48 and ct[0].startswith(f"| {hrs(1)} |") and ct[-1].startswith(f"| {hrs(len(ct))} |"), (len(cb), len(ct), ct[-1:])
finally: HR.BODY_MAX = _cap

# ---------- H10: the daily better/worse line ----------
rows = series(lambda i: 100 if i > 24 else 150, id="F2") + series(lambda i: 2.0 if i > 24 else 1.0, id="T1") + series(lambda i: 100 if i > 24 else 60, id="F4") + series(lambda i: 100, id="F3")
line = HR.daily_moves(rows, {"F2": "low", "T1": "high", "F4": "low", "F3": "low"}, NOW)
assert "הידרדרו" in line and "F2 +50%" in line and "T1 -50%" in line and "השתפרו" in line and "F4 -40%" in line and "F3" not in line, line
assert HR.daily_moves(series(lambda i: 100), {"F2": "low"}, NOW) == "ללא שינוי", "none past the threshold"
five = []
for k in range(7): five += series(lambda i, k=k: 100 if i > 24 else 130 + 10 * k, id=f"F{k + 1}")
assert HR.daily_moves(five, {f"F{k + 1}": "low" for k in range(7)}, NOW).count("+") == 5, "the 5 largest moves"

# merged_prs: parsed from `git log --name-only`; labels and closing issues from the gh cache
log = "\x01aaa111\t1800000100\tFix the lane count (#612)\n\ntools/runner/runner.py\ntools/runner/test_runner.py\n\x01bbb222\t1800000200\tNo number here\n\nREADME.md\n"
got = HR.merged_prs(lambda args: log, {"prs": [{"number": 612, "labels": [{"name": "owner-merge"}], "closingIssuesReferences": [{"number": 600}]}]}, NOW)
assert len(got) == 1 and got[0]["number"] == 612 and got[0]["sha"] == "aaa111" and got[0]["ts"] == 1800000100 and got[0]["paths"] == ["tools/runner/runner.py", "tools/runner/test_runner.py"], got
assert got[0]["labels"] == ["owner-merge"] and got[0]["issues"] == [600]
assert HR.merged_prs(lambda args: "", {}, NOW) == []
# ---------- no LLM, no network, no kid names ----------
src = (Path(__file__).parent / "health_regress.py").read_text(encoding="utf-8")
for bad in ("anthropic", "claude -p", "urllib.request", "requests.", "--force", "gh pr merge", "oren2/"):
    assert bad not in src.replace("`oren2/`", ""), f"health_regress.py must not contain {bad}"
print("OK test_health_regress")
