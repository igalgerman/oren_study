"""#2453 run_tool_tests.py: a PR run leaves out the nightly-only files, --all has every file, --game-readers keeps only files that name the game tree,
an unknown flag exits 2. Run: python3 tools/test_run_tool_tests.py"""
import subprocess, sys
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
print("test_run_tool_tests: ok")
