"""#3928: the merge-OK sweep reads ALL open issues (no 200 cap, #3874), so a PR whose issue is older than the newest 200 still gets its labels.
Run: python3 tools/runner/test_3928_sweep_issue_read.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import inspect, re, sys
sys.argv.append("--dry-run")
import watchdog as W

src = inspect.getsource(W.merge_ok_sweep_tick)
m = re.search(r'"issue",\s*"list",\s*"--state",\s*"open",\s*"--limit",\s*"(\d+)"', src)
assert m, "merge_ok_sweep_tick no longer reads the open-issue list"
assert int(m.group(1)) >= 1000, f"merge_ok_sweep_tick reads only {m.group(1)} open issues"
print("test_3928_sweep_issue_read: ok")
