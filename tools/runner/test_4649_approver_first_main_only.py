"""#4649: an approver-first PR whose head only moved by a main merge still gets an approver run (a carried Opus PASS is no approver APPROVE for the head)."""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys; sys.argv.append("--dry-run")
import runner as R, approver
H = "e" * 40
D = {"labels": []}
# Simulate unavailable prompt material at the external read boundaries.
R.gh = lambda *a, **k: (1, "")
R._pr_git = lambda *a, **k: lambda args: (1, "")
R.skip_model_run = lambda *a, **k: "main-merge"
calls = []
R.remote.start = lambda *a, **k: calls.append(1) or {"ok": True}
kinds = {"first": "privacy"}
R._approver_files = lambda pr, log=None: ([{"path": "x", "status": "modified"}], {})
approver.approver_first = lambda files, labels, pt: kinds["first"]
approver.needs_owner = lambda files, labels, pt: ""
assert R._approver_ask(41, H, [9], D, None) is True and len(calls) == 1, "approver-first main-only head must start the approver"
assert R._approver_mark(41, H, [9]).read_text(), "marker written"
kinds["first"] = ""
assert R._approver_ask(42, H, [10], D, None) is False and len(calls) == 1, "not approver-first: still skipped"
assert "main-merge" in R.approver_not_started_why(42, H, [10])
print("ok")
