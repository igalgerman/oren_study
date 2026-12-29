"""#4631: a refused / failed approver start always leaves a visible reason for the head (file + WAITING text + watchdog alarm), even when no log file is given."""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys; sys.argv.append("--dry-run")
import runner as R
H = "d" * 40
D = {"labels": []}
R._approver_files = lambda pr, log=None: (None, {})          # the file list could not be read (#4609)
# Simulate unavailable prompt material at the external read boundaries.
R.gh = lambda *a, **k: (1, "")
R._pr_git = lambda *a, **k: lambda args: (1, "")
R.skip_model_run = lambda *a, **k: ""
assert R._approver_ask(31, H, [5], D, None) is False
why = R.approver_not_started_why(31, H, [5])
assert "file list" in why, why                                # reason visible with NO log file
R._approver_files = lambda pr, log=None: ([{"path": "tools/runner/watchdog.py", "status": "modified"}], {})
R.remote.start = lambda *a, **k: {"ok": False, "error": "week brake: model starts held", "limit": False}
assert R._approver_ask(32, H, [6], D, None) is False
assert "week brake" in R.approver_not_started_why(32, H, [6])
R.remote.start = lambda *a, **k: {"ok": True}
assert R._approver_ask(33, H, [7], D, None) is True
assert R.approver_not_started_why(33, H, [7]) == ""           # started: no reason left
print("ok")
