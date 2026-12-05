# #2414: governor decision log. python3 tools/runner/test_governor_log.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys, json, io, contextlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.argv.append("--dry-run")
import governor as G
import runner as R

T = 1_800_000_000.0
RUNS = Path(os.environ["RUNNER_RUNS"])
usage = {"buckets": [{"kind": "seven_day", "pct": 40, "reset": T + 80 * 3600}]}
gv = {"lanes": 6, "stop": False, "week_pct": 40, "hours": 80, "b": 0.3, "fit": False, "why": "core", "rule": "core plan", "core_lanes": 6, "ci_gate": None}
run = {"labels": [11, 12], "types": {"new": 1, "review": 1}}

# synthetic usage: a CI gate cuts 6 -> 5, then a manual cap cuts 5 -> 2; each change is its OWN line
G.log_decision(gv, None, T, run, None, RUNS)
g2 = {**gv, "lanes": 5, "rule": "CI gate", "ci_gate": {"allowed": 5, "reason": "9 PRs waiting to merge"}}
G.log_decision(g2, 6, T + 300, run, None, RUNS)
cap = {"mode": "lanes", "n": 2, "until_merged": [2400]}
g3 = {**gv, "lanes": 2, "rule": "owner override", "core_lanes": 6}
G.log_decision(g3, 5, T + 600, run, cap, RUNS)
rows = G.read(RUNS)
assert [r["kind"] for r in rows] == ["tick", "tick", "change", "tick", "change"], rows
ch = [r for r in rows if r["kind"] == "change"]
assert (ch[0]["old"], ch[0]["new"], ch[0]["rule"]) == (6, 5, "CI gate"), ch[0]
assert (ch[1]["old"], ch[1]["new"], ch[1]["rule"]) == (5, 2, "owner override"), ch[1]
t = rows[1]; assert t["allowed"] == 5 and "9 PRs" in t["ci_gate"] and t["running"] == 2 and t["types"]["new"] == 1 and t["running_labels"] == [11, 12]
t3 = rows[3]; assert t3["cap"] == "lanes 2" and "#2400" in t3["cap_expiry"] and t3["formula_lanes"] == 6 and "formula 6, allowed 2" in t3["why_diff"], t3
assert t["week_pct"] == 40 and t["hours_left"] == 80 and abs(t["need_pct_h"] - 59 / 80) < 1e-9 and t["cost_src"] == "prior"
assert G._cap({"mode": "fast"}, T)[1].startswith("NO EXPIRY")                       # a cap without an expiry is called out

# the plain command
out = io.StringIO()
with contextlib.redirect_stdout(out): rc = G.main(["log", "--last", "2h"], now=T + 700)
txt = out.getvalue(); assert rc == 0 and "CHANGE: allowed lanes 6 -> 5 because CI gate" in txt and "CHANGE: allowed lanes 5 -> 2" in txt and "ALLOWED 5" in txt, txt
out = io.StringIO()
with contextlib.redirect_stdout(out): G.main(["log", "--last", "1m"], now=T + 7000)
assert "no governor lines" in out.getvalue()
assert G.main(["log", "--bogus"]) == 2 and G.main(["log", "--last", "x"]) == 2 and G.main(["nope"]) == 2     # unknown flag: exit 2

# at least one line every 5 min: tick() fills a gap from governor.json, and not before
(RUNS / "governor.json").write_text(json.dumps(g3), encoding="utf-8")
assert G.tick(T + 700, RUNS) is False and G.tick(T + 600 + 301, RUNS) is True and G.tick(T + 600 + 302, RUNS) is False

# the hourly lanes line comes from the log
h = G.hourly(T + 1000, RUNS); assert "2 allowed" in h and "formula 6" in h, h

# the runner hook writes the line (real governor_pass, no usage file -> still a line, never raises)
R.RUNS = RUNS; G.RUNS = RUNS
n0 = len(G.read(RUNS))
R.DRY = False
R.governor_pass(2, now=T + 5000, ready=3, running=R.running_info([{"number": 7, "labels": ["express"]}, {"number": 8, "labels": []}], [7, 8]))
rows = G.read(RUNS); assert len(rows) > n0 and rows[n0]["kind"] == "tick" and rows[n0]["types"] == {"new": 1, "review": 0, "fix": 0, "express": 1}, rows[n0:]
print("OK")
