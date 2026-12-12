"""#3751: the queue size only LIMITS the lane count, never raises it ("use it or lose it" lane raise deleted). Run: python3 tools/runner/test_3751_no_queue_raise.py (CI only)"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-3751-"); os.environ["OREN_TEST"] = "1"
import sys, json, time, re
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); sys.argv.append("--dry-run")
import runner as R

H = 3600; now = time.time()
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
R.CFG["auto_lanes"] = True; R.CFG["week_shape"] = {"fri_sat_bonus": 0}; R.GOV["ceiling"] = 4
R.owner_margin = lambda *a, **k: (lambda x, y: 0.0); R.credit_step = lambda gv, *a, **k: gv
R.tell_orchestrator = R.log_line = lambda *a, **k: None

def gpass(pct, left_h, ready, busy, w0, age=30, keep_prev=False):
    for f in ("governor.json", "usage_hist.jsonl", "usage.json"):
        if f != "governor.json" or not keep_prev: (R.RUNS / f).unlink(missing_ok=True)
    rows = [(20, w0), (2, w0)]
    (R.RUNS / "usage_hist.jsonl").write_text("".join(json.dumps({"at": now - t * H, "week": w, "busy": busy, "stages": 0}) + "\n" for t, w in rows))
    if pct is not None: (R.RUNS / "usage.json").write_text(json.dumps({"five_h_pct": None, "week_pct": pct, "at": iso(now - age), "week_reset": iso(now + left_h * H)}))
    else: (R.RUNS / "usage.json").unlink(missing_ok=True)
    return R.governor_pass(busy, now=now, ready=ready, models={})

# 1. 99 % of the week used, 70 min left, many ready, 4 busy -> 1 lane (not the ready count, not the ceiling)
_mr = R.measured_rates; R.measured_rates = lambda *a, **k: {"cost": 0.8, "base_h": 0.1}      # measured: 0.8 %/h per busy agent
g = gpass(99, 70 / 60, 40, 4, w0=98); assert g["lanes"] == 1, g
R.measured_rates = _mr
# 2. 85 % used, 6 h left, 44 ready -> 4 lanes (the formula, at the ceiling); 2 ready -> 2 (the queue only limits)
assert gpass(85, 6, 44, 0, w0=80)["lanes"] == 4
assert gpass(85, 6, 2, 0, w0=80)["lanes"] == 2
# the same inside the old use-it window (reset under 3 h away): many ready never lifts the count past the formula
assert gpass(85, 2, 44, 0, w0=84)["lanes"] <= 4 and gpass(85, 2, 44, 0, w0=84)["lanes"] == gpass(85, 2, 2000, 0, w0=84)["lanes"]   # more ready never gives more
# 3. a missing, stale or other-week reading gives the floor, never the previous count
assert gpass(85, 6, 44, 0, w0=80)["lanes"] == 4
for name, g in [("missing", gpass(None, 0, 44, 0, w0=80, keep_prev=True)), ("stale", gpass(85, 6, 44, 0, w0=80, age=5 * H, keep_prev=True)),
                ("other week", gpass(85, -1, 44, 0, w0=80, keep_prev=True))]:
    assert g["lanes"] == 1 and "use it or lose it" not in json.dumps(g), (name, g)
# 4. no step in governor_pass raises the count because of the queue size
src = (Path(__file__).resolve().parent / "runner.py").read_text(encoding="utf-8")
assert "use_it_step" not in src and '"use it or lose it"' not in src
import use_it; assert not hasattr(use_it, "apply")
print("test_3751: ok")
