"""#3528 away switch. Run: python3 tools/runner/test_away.py
Seams: governor.main (away on/off, status), away.active (expiry), runner.owner_margin / forecast_step (the 2 points kept), runner.away_step (the 98 % stop)."""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-away-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys, json, io, contextlib; sys.argv.append("--dry-run")
import away as A, governor as G, runner as r, budget_zero as B, israel_time

H = 3600
RESET = 1_800_000_000
NOW = RESET - 100 * H
RATES = {"base_h": 0.1, "cost": 0.3, "busy": 3.0, "source": "measured"}
def run(argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): rc = G.main(argv, NOW)
    return rc, buf.getvalue()
def put_gov(week):
    (r.RUNS / "governor.json").write_text(json.dumps({"week_reset": RESET, "week_pct": week, "at": NOW}))

# 1. on / off, with an end time; unknown flag and missing hours are refused
put_gov(50.0)
assert run(["away", "on"])[0] == 1 and not A.active(NOW, r.RUNS)
assert run(["away", "on", "--bogus"])[0] == 2
rc, out = run(["away", "on", "--for", "10"])
assert rc == 0 and A.active(NOW, r.RUNS), out
assert A.end_of(A.load(r.RUNS), NOW) == NOW + 10 * H
# status says in one line that away is on and until when
st = G.status(NOW, r.RUNS)
assert sum(1 for l in st.splitlines() if "away: ON" in l) == 1 and israel_time.fmt(NOW + 10 * H) in st, st
assert run(["away", "off"])[0] == 0 and not A.active(NOW, r.RUNS)
assert "away: ON" not in G.status(NOW, r.RUNS)

# 2. expiry: at its end time, and at the weekly reset even when the end time is later
run(["away", "on", "--for", "10"])
assert A.active(NOW + 10 * H - 1, r.RUNS) and not A.active(NOW + 10 * H + 1, r.RUNS)
A.save({"until": RESET + 50 * H, "reset": RESET, "set": NOW}, r.RUNS)
assert A.active(RESET - 1, r.RUNS) and not A.active(RESET + 1, r.RUNS), "ends at the weekly reset"
A.turn_on(200, NOW, RESET, r.RUNS)
assert A.load(r.RUNS)["until"] == RESET, "an end past the reset is cut to the reset"

# 3. while away the points kept for the owner are 2 (not the busy days' 12), so the budget has room
f = A.margin(NOW, RESET)
assert abs(f(NOW, RESET) - 2.0) < 1e-9 and abs(f(NOW, NOW + 50 * H) - 1.0) < 1e-9 and f(RESET, RESET + H) == 0.0
r.owner_margin = r.owner_margin   # real one, away on:
assert abs(r.owner_margin(NOW, None, RATES, RESET)(NOW, RESET) - 2.0) < 1e-6
gv = r.forecast_step({"week_pct": 60.0, "week_reset": RESET, "lanes": 3}, RATES, NOW, [])
assert abs(gv["owner_kept"] - 2.0) < 1e-6, gv
# budget 0 with 12 kept points holds (share (100-72-12-10)/30 = 0.2 < 0.30); with only 2 kept the same week has room (#3541)
tgt = 100.0
assert B.apply({**gv, "week_pct": 72.0, "owner_kept": 12.0, "stop": False}, NOW, tgt)["lanes"] == 0
assert "budget_zero" not in B.apply({**gv, "week_pct": 57.9, "owner_kept": A.AWAY_KEPT, "stop": False}, NOW, tgt), "away: workers start at once while the week has room"
A.turn_on(10, NOW, RESET, r.RUNS); A.turn_off(r.RUNS)
assert r.owner_margin(NOW, None, RATES, RESET)(NOW, NOW + 3600) >= 0.0   # off: the normal margin function

# 4. the 98 % stop: no new worker at 98 or more, only while away
A.turn_on(10, NOW, RESET, r.RUNS)
base = {"lanes": 3, "stop": False, "week_pct": 97.9, "week_reset": RESET, "why": "auto"}
assert not r.away_step(base, NOW)["stop"] and r.away_step(base, NOW)["lanes"] == 3
s = r.away_step({**base, "week_pct": 98.0}, NOW)
assert s["stop"] and s["lanes"] == 0 and s["rule"] == "away stop", s
assert r.away_step({**base, "week_pct": 98.0}, NOW + 11 * H)["lanes"] == 3, "expired: no stop"
A.turn_off(r.RUNS)
assert not r.away_step({**base, "week_pct": 98.5}, NOW)["stop"], "off: no away stop"
print("away ok")
