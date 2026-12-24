"""#2453 run_tool_tests.py: a PR run leaves out the nightly-only files, --all has every file, --game-readers keeps only files that name the game tree,
an unknown flag exits 2,
#2540 a file over the per-file time limit is killed (with its child processes), named and fails the run. Run: python3 tools/test_run_tool_tests.py"""
import contextlib, io, os, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
def lst(*a):
    p = subprocess.run([sys.executable, "tools/run_tool_tests.py", "--list", *a], cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, p.stderr
    return set(p.stdout.split())
pr, full, readers, wk = lst(), lst("--all"), lst("--game-readers"), lst("--all", "--game-readers")
assert "tools/runner/test_bench.py" not in pr and "tools/runner/test_bench.py" in full, "test_bench is nightly only"
assert full - pr == {"tools/runner/test_bench.py"}, "only the nightly-only files differ"
assert readers < pr and 0 < len(readers) < len(pr) / 2, (len(readers), len(pr))
assert "tools/test_infra_no_game_tree.py" in readers, "a file that names the game tree stays in the second run"
assert wk <= full and wk >= readers
p = subprocess.run([sys.executable, "tools/run_tool_tests.py", "--nope"], cwd=str(ROOT), capture_output=True); assert p.returncode == 2
# #5547: tools/test_garden.py is the gardener SCRIPT (it reads GitHub and can open an issue), not a test: never run; its test is test_test_garden.py
assert "tools/test_garden.py" not in full and "tools/test_test_garden.py" in pr
# #5547: a file over the time budget fails the run (a real retry sleep left in a test made the PR run slow: CI duration, health metric F7)
sys.path.insert(0, str(ROOT / "tools")); import run_tool_tests as R
assert R.over_budget([(3.0, "a.py"), (R.FILE_BUDGET_S + 1, "slow.py")]) == ["slow.py"] and R.over_budget([(R.FILE_BUDGET_S, "a.py")]) == []
R.files, R.run_one, R.FILE_BUDGET_S = (lambda *a: ["slow.py"]), (lambda f: (f, 0, 5.0, "")), 1
buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = R.main([])
assert rc == 1 and "OVER BUDGET: slow.py" in buf.getvalue(), buf.getvalue()
# #2540: one hung file took CI from 8 to 17 minutes and stayed green. The child of the hung test holds the output open, like a hung `gh` call.
with tempfile.TemporaryDirectory() as tmp:
    (Path(tmp) / "tools").mkdir()
    (Path(tmp) / "tools" / "test_hang.py").write_text(
        "import subprocess, sys\nprint('started', flush=True)\nsubprocess.run([sys.executable, '-c', 'import time; time.sleep(60)'])\n")
    (Path(tmp) / "tools" / "test_fine.py").write_text("print('fine')\n")
    t0 = time.time()
    p = subprocess.run([sys.executable, str(ROOT / "tools" / "run_tool_tests.py")], cwd=tmp, capture_output=True, text=True, encoding="utf-8",
                       env=dict(os.environ, TOOLS_FILE_TIMEOUT="3"), timeout=40)
    assert p.returncode == 1, (p.returncode, p.stdout)
    assert "FAILED: tools/test_hang.py" in p.stdout and "over the 3s limit" in p.stdout and "started" in p.stdout, p.stdout
    assert "FAILED: tools/test_fine.py" not in p.stdout and "1 failed" in p.stdout, p.stdout
    assert time.time() - t0 < 30, "the hung file's child was not stopped"
print("test_run_tool_tests: ok")
