# #2414: governor decision log. python3 tools/runner/test_governor_log.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys, json, io, contextlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.argv.append("--dry-run")
import governor as G
import runner as R; R.CFG["auto_lanes"] = False      # #2412: this suite logs the old governor rules (CI gate, owner override, stop); test_auto_lanes.py covers the automatic ones
import ci_gate as CG

T = 1_800_000_000.0
RUNS = Path(os.environ["RUNNER_RUNS"])
usage = {"buckets": [{"kind": "seven_day", "pct": 40, "reset": T + 80 * 3600}]}
gv = {"lanes": 6, "stop": False, "week_pct": 40, "hours": 80, "b": 0.3, "fit": False, "why": "core", "rule": "core plan", "core_lanes": 6, "ci_gate": None}
run = {"labels": [11, 12], "types": {"new": 1, "review": 1}}

# --- the REAL path (#2414 review): governor_pass with usage + CI signals + an override file; nothing hand-sets rule/core_lanes
R.DRY = False; R.RUNS = RUNS; G.RUNS = RUNS; R.CFG["auto_lanes"] = False   # #2412: this test covers the old lane-count path (CI gate, owner override)
from datetime import datetime, timezone
iso = lambda x: datetime.fromtimestamp(x, timezone.utc).isoformat()
def usage(now, week=20): (RUNS / "usage.json").write_text(json.dumps({"at": iso(now), "buckets": [{"kind": "seven_day", "pct": week, "reset": iso(now + 120 * 3600)}, {"kind": "five_hour", "pct": 5, "reset": iso(now + 3 * 3600)}]}), encoding="utf-8")
def signals(now, waiting): (RUNS / "ci_signals.json").write_text(json.dumps({**CG.signals(waiting, 0, 2.0, 2.0), "at": now, "ok": True}), encoding="utf-8")
def ticks(): return [r for r in G.read(RUNS) if r["kind"] == "tick"]
def changes(): return [r for r in G.read(RUNS) if r["kind"] == "change"]
run = R.running_info([{"number": 11, "labels": []}, {"number": 12, "labels": []}, {"number": 13, "labels": ["express"]}], [11, 12, 13])
usage(T); signals(T, 0)
gv0 = R.governor_pass(3, now=T, ready=30, running=run)
base = gv0["lanes"]; assert base >= 3 and len(ticks()) == 1 and not changes(), (base, G.read(RUNS))
r0 = ticks()[0]
assert r0["need_pct_h"] == gv0["need"], (r0["need_pct_h"], gv0["need"])                      # the governor's own figure, not recomputed
assert r0["formula_lanes"] == gv0["formula_lanes"] == base and r0["why_diff"] == "same as the formula", r0
assert "backlog clear" in r0["ci_gate"] and r0["types"] == {"new": 2, "review": 0, "fix": 0, "express": 1}, r0
# a CI backlog (#2606): the gate only warns, the lane count stays the formula number, no change line
signals(T + 400, 9)
gv1 = R.governor_pass(3, now=T + 400, ready=30, running=run)
assert gv1["lanes"] == base and not changes(), (gv1["lanes"], base)
r1 = ticks()[-1]; assert "PRs waiting" in r1["ci_gate"] and r1["formula_lanes"] == base and r1["why_diff"] == "same as the formula" and r1["allowed"] == base, r1
# an owner cap: the real override_step; its own change line, with the cap and its expiry in the tick
(RUNS / "override.json").write_text(json.dumps({"mode": "lanes", "n": 1, "until": T + 5 * 3600}), encoding="utf-8")
R.CFG["auto_lanes"] = True      # #2412: with automatic lanes the override is ignored (checked next); the override line itself is checked after, with auto lanes off (#2448)
signals(T + 780, 0)      # #2460: the auto-lanes check must not depend on the CI gate (a backlog there lowered the count to 1 in CI): clear signals
_auto0 = R.CFG.get("auto_lanes")      # #4427: restored in finally; the override is judged against a pass WITHOUT override.json, not against lanes > 1
try:
    R.CFG["auto_lanes"] = True
    gv_auto = R.governor_pass(3, now=T + 780, ready=30, running=run)       # override.json (n=1) is on disk: auto lanes ignore it  # #2412
    _ov = (RUNS / "override.json"); _txt = _ov.read_text(encoding="utf-8"); _ov.unlink()
    try: gv_plain = R.governor_pass(3, now=T + 781, ready=30, running=run)
    finally: _ov.write_text(_txt, encoding="utf-8")
finally: R.CFG["auto_lanes"] = False if _auto0 is None else _auto0
assert gv_auto["lanes"] == gv_plain["lanes"] and "override" not in gv_auto, (gv_auto["lanes"], gv_plain["lanes"])    # the #2444 pin turns auto lanes off for the rest
signals(T + 800, 4)      # hold: the gate keeps its count
_auto = R.CFG.get("auto_lanes"); R.CFG["auto_lanes"] = False      # #2448: the override path is tested with auto lanes off (auto ignores it, so the test no longer depends on the CI gate)
gv2 = R.governor_pass(3, now=T + 800, ready=30, running=run)
ch = changes(); assert gv2["lanes"] == 1 and ch[-1]["new"] == 1 and ch[-1]["rule"].startswith("owner override"), (gv2["lanes"], ch)
r2 = ticks()[-1]; assert r2["cap"] == "lanes 1" and r2["cap_expiry"].startswith("at ") and r2["allowed"] == 1, r2
R.CFG["auto_lanes"] = _auto if _auto is not None else True
assert G._cap({"mode": "fast"}, T)[1].startswith("NO EXPIRY")                       # a cap without an expiry is called out
# the same decision again: a tick but NO new change line
n = len(changes()); R.governor_pass(3, now=T + 1100, ready=30, running=run); assert len(changes()) == n
# a stop: lanes stay, allowed is 0: ONE change line (not one per pass)
(RUNS / "override.json").unlink()
usage(T + 1200, week=99)
for k in range(3): R.governor_pass(3, now=T + 1200 + 60 * k, ready=30, running=run)
stop = [c for c in changes() if c["new"] == 0]; assert len(stop) == 1, changes()

# review / fix stage: the lane writes .runs/stage-<n> while its step runs
seen = []
@R.staged("review")
def fake_review(n): seen.append((RUNS / f"stage-{n}").read_text())
fake_review(21); assert seen == ["review"] and not (RUNS / "stage-21").exists()
(RUNS / "stage-31").write_text("fix"); (RUNS / "stage-32").write_text("review")
ty = R.running_info([{"number": k, "labels": []} for k in (31, 32, 33)], [31, 32, 33])["types"]; assert ty == {"new": 1, "review": 1, "fix": 1, "express": 0}, ty
for f in ("stage-31", "stage-32"): (RUNS / f).unlink()
assert callable(R.remote_review) and callable(R.remote_fix) and callable(R.remote_task)

# the plain command
now_ = T + 2000
out = io.StringIO()
with contextlib.redirect_stdout(out): rc = G.main(["log", "--last", "2h"], now=now_)
txt = out.getvalue(); assert rc == 0 and "CHANGE: allowed lanes" in txt and "because owner override" in txt, txt
out = io.StringIO()
with contextlib.redirect_stdout(out): G.main(["log", "--last", "1m"], now=T + 90000)
assert "no governor lines" in out.getvalue()
assert G.main(["log", "--bogus"]) == 2 and G.main(["log", "--last", "x"]) == 2 and G.main(["nope"]) == 2     # unknown flag: exit 2
T = T + 1200 + 120      # the clock of the last logged line

# at least one line every 5 min: tick() fills a gap from governor.json, and not before
(RUNS / "governor.json").write_text(json.dumps({"lanes": 2, "stop": False, "why": "x", "formula_lanes": 4}), encoding="utf-8")
assert G.tick(T + 100, RUNS) is False and G.tick(T + 301, RUNS) is True and G.tick(T + 302, RUNS) is False

# the hourly lanes line comes from the log
h = G.hourly(T + 1000, RUNS); assert "allowed" in h and "running" in h, h
# a formula the decision does not carry is never "the same as the formula"
assert "formula unknown" in G.entry({"lanes": 2, "stop": False, "why": "x"}, T)["why_diff"]
print("OK")

# --- #2630: the need line names the target really used and the formula (week 18, 141 h, target 94 = 99 - 5 reserve, need 0.44 after base burn + tail)
_r = {"week_pct": 18, "hours_left": 141, "need_pct_h": 0.44, "target_pct": 94, "reserve_pct": 5}
_t = G.need_formula(_r)
assert "target 94% (99% minus 5% reserve)" in _t and "(94 - 18) / 141 h = 0.54%/h in all" in _t and "needs 0.44%/h" in _t, _t
_t = G.need_formula({**_r, "target_pct": 99, "reserve_pct": 0, "need_pct_h": 0.57})     # no reserve: the plain 0.57
assert "target 99%" in _t and "= 0.57%/h in all" in _t and "minus 0.00" in _t, _t
assert "for 99% at week end" not in G.plain({**ticks()[0], "target_pct": 94}) and "(94 - " in G.plain({**ticks()[0], "target_pct": 94, "reserve_pct": 5, "week_pct": 18, "hours_left": 141, "need_pct_h": 0.44})
print("need formula ok")
