"""A running approver covers equivalent heads until its verdict or timeout."""
import json
import os
import tempfile
from unittest.mock import Mock, patch

os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="4611-approver-")
import runner as R

old, *merges, edited = [digit * 40 for digit in "abcde"]
issues, pr = [17], 71
d = {"labels": ["owner-merge"], "body": "Fixes #17"}
comments = []
R._trusted = lambda comment: True
R.gh = lambda *a, **k: (0, json.dumps({"headRefName": "lane/17", "comments": comments}))
files = [{"path": "example.py", "status": "modified"}]
R._approver_files_read = lambda *a, **k: (files, {}, "ok")
R.remote.start = Mock(return_value={"ok": True})

def history(cmd, **kwargs):
    args = cmd[1:]
    if args[0] == "fetch":
        return 0, ""
    if args[0] == "merge-base":
        return 0, "base"
    if args[:2] == ["diff", "--name-only"]:
        return 0, "example.py"
    if args[0] == "rev-parse":
        return 0, "edited blob" if args[1].startswith(edited) else "original blob"
    if args[0] == "rev-list":
        return 0, f"{edited} {merges[-1]}"
    if args[0] == "diff-tree":
        return 0, "example.py"
    raise AssertionError(cmd)

R.run = history
assert R._approver_ask(pr, old, issues, d)
code = R._approver_code(pr, old, issues)
for head in merges:
    assert not R._approver_ask(pr, head, issues, d), "duplicate approver for a clean main merge"
    assert not R._approver_ok(pr, head, d), "a pending approver has given no approval"
    assert R.approver_first_stuck(pr, head, issues) == ""
assert R.remote.start.call_count == 1
with patch.object(R, "REVIEW_OK", return_value=False), patch.object(R, "MERGE_OK", return_value="closed"):
    try:
        R.model_gate_wait(pr, merges[-1], d, issues)
    except R.MergeOkWaiting as wait:
        assert wait.model and R.merge_ok_hold(issues[0], wait)
    else:
        raise AssertionError("an equivalent pending approval must hold the merge")
with patch.object(R, "_pr_git", wraps=R._pr_git) as fetch:
    for _ in range(2):
        assert R.held_merge_ok(issues[0], {"sha": merges[-1]})
    fetch.assert_not_called()
assert "no new approver run" in R.approver_not_started_why(pr, merges[-1], issues)

# An own change can start immediately, even while the old approver is pending.
assert R._approver_ask(pr, edited, issues, d)
assert R.remote.start.call_count == 2

# The original verdict is enough for all three heads, even on the next pass.
comments[:] = [{"body": f"approver PR #{pr} head {old} APPROVE {code}"}]
assert not R.held_merge_ok(issues[0], {"sha": merges[-1]})
for head in merges:
    assert R._approver_ok(pr, head, d), head
    assert not R._approver_ask(pr, head, issues, d)
assert R.remote.start.call_count == 2

for other_pr, verdict in [(72, "REJECT"), (73, "")]:
    comments.clear()
    assert R._approver_ask(other_pr, old, [other_pr], d)
    code = R._approver_code(other_pr, old, [other_pr])
    if verdict:
        comments.append({"body": f"approver PR #{other_pr} head {old} REJECT {code}\nOWNER-ONLY: no\nTEST: FAIL"})
        assert R._approver_ask(other_pr, merges[0], [other_pr], d), "a fixable REJECT still allows a new run"
    else:
        started = R._approver_mark(other_pr, old, [other_pr]).stat().st_mtime
        with patch.object(R.time, "time", return_value=started + R.APPROVER_ANSWER_MIN * 60 + 1):
            assert R._approver_ask(other_pr, merges[0], [other_pr], d), "a silent run must not suppress starts indefinitely"

comments.clear()
reject_pr = 74
assert R._approver_ask(reject_pr, old, [reject_pr], d)
assert not R._approver_ask(reject_pr, merges[0], [reject_pr], d)
code = R._approver_code(reject_pr, old, [reject_pr])
count = R.remote.start.call_count
comments.append({"body": f"approver PR #{reject_pr} head {old} REJECT {code}\nOWNER-ONLY: yes\nOWNER-CARD: secret-or-money\nTEST: FAIL"})      # #5299: the one REJECT that is the owner's
assert not R._approver_ask(reject_pr, merges[0], [reject_pr], d)
assert R.remote.start.call_count == count
assert R._approver_rcarry_of(reject_pr, merges[0], [reject_pr]) == old

# An unreadable history comparison is logged without exposing the exception text.
with patch.object(R, "_pr_git", side_effect=OSError("private detail")), patch.object(R, "log_line") as log:
    assert not __import__("approver").pending_equivalent(R, reject_pr, edited, [reject_pr])  # answered
    comments.clear()
    assert not __import__("approver").pending_equivalent(R, reject_pr, edited, [reject_pr])
    log.assert_called_once()
    assert "pending approver check failed (OSError)" in log.call_args.args[0]
    assert "private detail" not in log.call_args.args[0]

print("ok #4611 waits for the equivalent head's approver")
