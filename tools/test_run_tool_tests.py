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
# #5547: the PR run is split into parts that run side by side: together they are the whole list, no file twice, and the parts are even in size
parts = [lst("--part", f"{i}/2") for i in (1, 2)]
assert parts[0] | parts[1] == pr and not parts[0] & parts[1] and abs(len(parts[0]) - len(parts[1])) <= 1, [len(x) for x in parts]
for bad in ("0/2", "3/2", "2", "a/b", "1/0"):
    p = subprocess.run([sys.executable, "tools/run_tool_tests.py", "--list", "--part", bad], cwd=str(ROOT), capture_output=True); assert p.returncode == 2, bad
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
# #5600: a file that fails only by its time limit is run once more; a real assertion failure is not retried
def attempts(results, budget=90):
    seen = []
    def one(f): seen.append(f); return (f, *results[min(len(seen), len(results)) - 1])
    R.files, R.run_one, R.FILE_BUDGET_S = (lambda *a: ["x.py"]), one, budget
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): rc = R.main([])
    return rc, len(seen), buf.getvalue()
slow, fast, killed = (0, 91.0, ""), (0, 48.0, ""), (R.KILLED, 300.0, "\nstopped: over the 300s limit per test file\n")
rc, k, out = attempts([slow, fast]); assert (rc, k) == (0, 2) and "OVER BUDGET" not in out and "0 failed" in out, out
rc, k, out = attempts([killed, fast]); assert (rc, k) == (0, 2) and "FAILED: x.py" not in out, out
rc, k, out = attempts([slow, slow, fast]); assert (rc, k) == (1, 2) and "OVER BUDGET: x.py" in out, out
rc, k, out = attempts([killed, killed, fast]); assert (rc, k) == (1, 2) and "FAILED: x.py" in out, out
rc, k, out = attempts([(1, 5.0, "AssertionError"), fast]); assert (rc, k) == (1, 1) and "FAILED: x.py" in out, out
rc, k, out = attempts([(1, 95.0, "AssertionError"), fast]); assert (rc, k) == (1, 1), out
# #5260: only a file really stopped at the limit is retried, not one whose own output holds that text; one that printed a failure before it hung is not
rc, k, out = attempts([(1, 5.0, killed[2]), fast]); assert (rc, k) == (1, 1), out
rc, k, out = attempts([(R.KILLED, 300.0, "Traceback (most recent call last):\nAssertionError" + killed[2]), fast]); assert (rc, k) == (1, 1) and "FAILED: x.py" in out, out
# #5260: more than RETRY_MAX slow files = no retry (they run one at a time: the job's time cap would come first); a real failure is named before any retry
def many(n):
    seen = []
    def one(f): seen.append(f); return (f, 1, 5.0, "") if f == "bad.py" else (f, *(killed if seen.count(f) == 1 else fast))
    R.files, R.run_one, R.FILE_BUDGET_S = (lambda *a: [f"s{i}.py" for i in range(n)] + ["bad.py"]), one, 90
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): rc = R.main([])
    return rc, len(seen), buf.getvalue()
rc, k, out = many(R.RETRY_MAX); assert (rc, k) == (1, 2 * R.RETRY_MAX + 1) and out.index("FAILED: bad.py") < out.index("RETRY") and "1 failed" in out, out
rc, k, out = many(R.RETRY_MAX + 1); assert (rc, k) == (1, R.RETRY_MAX + 2) and "RETRY:" not in out and "FAILED: s0.py" in out, out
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
# #6053: the test imports only stdlib. Use an unsupported URL scheme so a
# regression fails locally without accessing a server.
with tempfile.TemporaryDirectory() as tmp:
    fixture = Path(tmp)
    (fixture / "tools").mkdir()
    playlog = ROOT / "tools" / "playlog.py"
    (fixture / "tools" / "test_child.py").write_text(
        "import subprocess, sys\n"
        f"r = subprocess.run([sys.executable, {str(playlog)!r}, 'day', '2026-11-27'], "
        "capture_output=True, text=True)\n"
        'assert r.returncode == 1 and "BLOCKED (#5974)" in r.stdout, r.stdout + r.stderr\n',
        encoding="utf-8",
    )
    env = dict(os.environ, OREN_SITE="no-network://playlog", OREN_HOME=tmp, OREN_ENV=str(fixture / "no.env"))
    for name in ("OREN_TEST", R.CHILD, "LOG_READ_KEY"):
        env.pop(name, None)
    p = subprocess.run([sys.executable, str(ROOT / "tools" / "run_tool_tests.py")],
                       cwd=tmp, env=env, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert p.returncode == 0 and "1 files, 0 failed" in p.stdout, p.stdout + p.stderr
print("test_run_tool_tests: ok")
