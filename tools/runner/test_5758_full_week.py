"""#5758: enough work can start to use the whole week: shared files hold nobody, the big files take 3 tasks, a run that only waits holds no file for ANY reader,
the cloud slots reach the governor ceiling, and the Opus window ends by itself. Run: python3 tools/runner/test_5758_full_week.py"""
import os, sys, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fakegh; fakegh.install()
import doublework as D, runner as R, ready_hold as H, runner_samefile as S, tomllib
from pathlib import Path

BIG, ONE = "tools/runner/runner.py", "tools/runner/eta.py"
go = lambda f, *ns: [(n, f"edit {f}") for n in ns]
# 1. shared files never hold; others do
for f in ("docs/agents/two-machines.md", "tools/owner_scripts/registry.json", "tools/owner_scripts/TEMPLATE.py", "tools/runner/config.toml", ".github/workflows/tests.yml"):
    assert D.overlap_why(1, f"edit {f}", go(f, 2, 3, 4)) == "", f
assert "#2" in D.overlap_why(1, f"edit {ONE}", go(ONE, 2))
assert ONE in D.overlap_why(1, f"docs/a.md and {ONE}", [(2, f"docs/a.md and {ONE}")]), "a real file still holds beside a shared one"
# 2. the big files: 3 tasks at once, one issue listed twice counts once; a waiting owner order keeps its file alone
assert D.overlap_why(1, f"edit {BIG}", go(BIG, 2, 3)) == "" and "#4" in D.overlap_why(1, f"edit {BIG}", go(BIG, 2, 3, 4))
assert D.overlap_why(1, f"edit {BIG}", go(BIG, 2, 2, 2)) == ""
assert "#2" in D.overlap_why(1, f"edit {BIG}", go(BIG, 2), one=True)
def iss(n, f, *l): return {"number": n, "labels": list(l) or ["ready-for-agent", "pack"], "body": f"edit {f}", "createdAt": f"2026-01-{n:02d}"}
picks = [iss(n, BIG) for n in (11, 12, 13, 14)]
assert sorted(S.pick_clashes(picks, [], lambda n: False)) == [14], "one pass starts 3, the 4th waits"
# 3. the readers agree with the start rule about a run that only waits
run, me = iss(20, ONE, "in-progress"), iss(21, ONE)
assert H._same_file_fn([run, me])(me) and S.working_only([run]) == [(20, f"edit {ONE}")]
R.mark_pass(20, kick=lambda: None)
assert not H._same_file_fn([run, me])(me) and S.working_only([run]) == [], "waits for its merge: holds no file"
order = iss(22, BIG, "ready-for-agent", "pack", "owner-order")
assert H._same_file_fn([order, iss(23, BIG)])(iss(23, BIG)), "a ready owner order keeps its file"
# 4. the smart window
T = R._ts("2026-12-26T15:00:00Z"); U = "2026-12-26T15:00:00Z"
assert R.smart_start("sonnet", T - 1, U) == "opus" and R.smart_start("sonnet", T, U) == "sonnet"
assert R.smart_start(R.MODEL_IDS["fable"], T - 1, U) == R.MODEL_IDS["fable"] and R.smart_start("opus", T - 1, U) == "opus"
assert R.smart_start("sonnet", T - 1, "") == "sonnet" and R.smart_start("sonnet", T - 1, "bad") == "sonnet"
R.CFG["smart_until"] = "2099-01-01T00:00:00Z"; assert R.smart_start("sonnet") == "opus", "the live call: config + clock"
R.CFG["smart_until"] = "2020-01-01T00:00:00Z"; assert R.smart_start("sonnet") == "sonnet"
R.CFG["smart_until"] = "2099-01-01T00:00:00Z"; R.write_rung(32, "sonnet", "medium"); (R.RUNS / "32" / "rung.blocked").write_text("wait")
assert R.restart_pick(32, "opus", "medium")[0] == "sonnet", "a kept rung goes back to Sonnet"
src = Path(R.__file__).read_text(encoding="utf-8"); assert "restart_pick(n, wm, eff); wm = smart_start(wm, log=log)" in src, "so the window is applied after it"
# 5. the cloud slots never stop a pass below the governor's number
c = tomllib.loads((Path(R.__file__).parent / "config.toml").read_text(encoding="utf-8"))
assert c["remote_lanes"] >= c["governor_ceiling"]
# 6. a fix round that waits sees the stop end: the governor's decision is read again at every poll
import json, time, lane_count as L
def gov(**k): (R.RUNS / "governor.json").write_text(json.dumps({"lanes": 7, "stop": False, "at": time.time(), **k}))
real, naps = R.time.sleep, []
def nap(s): naps.append(s); gov(); assert len(naps) < 5, "still waits after the stop ended"
L.read_working = lambda runs, now: {"n": 0, "labels": [], "at": now}
R.time.sleep = nap
try:
    assert R.wait_fix_lane(30, ["P1"]) is True and not naps, "no governor.json: the round goes at once, as before"
    gov(stop=True); assert R.wait_fix_lane(31, ["P1"]) is True and len(naps) == 1, naps
finally: R.time.sleep = real
# the task's own Files line decides: a file only mentioned in the text locks nothing; no line (or one with no path) = the whole text counts
F = D.files_of
assert F("Keep the lines `tools/x/a.py` replaces.\n\nFiles: tools/y/b.py, CLAUDE.md") == {"tools/y/b.py", "CLAUDE.md"}
assert F("Change tools/x/a.py as FLOW.md says") == {"tools/x/a.py"}
assert F("Change tools/x/a.py\n## Files:\n- tools/y/b.py") == {"tools/x/a.py", "tools/y/b.py"}
assert F("Change tools/x/a.py\nFiles: a.py, b.py") == {"tools/x/a.py"}
assert not D.overlap_why(1, "Like tools/x/a.py.\nFiles: tools/y/b.py", [(2, "Files: tools/x/a.py")])
assert D.overlap_why(1, "Files: tools/y/b.py", [(2, "Files: tools/x/a.py, tools/y/b.py")])
print("ok")
