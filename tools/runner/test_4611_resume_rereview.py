"""A merge resume on a main-only head reuses the previous Opus PASS."""
import json
import os
import tempfile
from unittest.mock import Mock

os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="4611-resume-")
import review_log
import runner as R

heads = [digit * 40 for digit in "abcd"]
pr, issue = 71, {"number": 17, "labels": ["pack"], "title": "test"}
review_log.record(pr, heads[0], "opus", "high", "review", "pass", R.RUNS)
R.CFG.update(ci_merge=True, review_cut=True)
R.find_pr = lambda n: pr
R.gh = lambda *a, **k: (0, json.dumps({"headRefName": "lane/17", "comments": [], "commits": []}))
R.run = Mock(return_value=(0, ""))
R.remote.pr_where = lambda *a, **k: (pr, "lane/17", R.REPO)
R.remote.start = R.agent = Mock(side_effect=AssertionError("unexpected model start"))
R.remote_review = Mock(side_effect=AssertionError("unexpected re-review"))
R.fresh_tester = lambda: Mock(**{"gate.return_value": ("merge", "T0", "")})
R.block = lambda *a, **k: None

def history(cmd, **kwargs):
    args = cmd[1:]
    if args[0] == "merge-base":
        return 0, "base"
    if args[0] == "fetch":
        return 0, ""
    if args[:2] == ["diff", "--name-only"]:
        return 0, "pr.py\n"
    if args[0] == "rev-parse":
        return 0, "unchanged PR blob"
    raise AssertionError(cmd)

R.run.side_effect = history
for head in heads[1:]:
    R.head_oid = R.head_oid_live = lambda pr: head      # #6748: the reviewed head is read live
    R.set_resume(issue["number"], "merge", "", head)
    attempted = []

    def integrate(n, wt, log, over, sha, **kwargs):
        attempted.append(sha)
        if len(attempted) == 1:
            return 9, "no PASS recorded for this head"
        raise R.MergeOkWaiting("waiting for merge-OK", pr=pr, sha=sha, issues=[n])

    R.ci_integrate = integrate
    result = R.process_locked(issue)
    assert R.remote_review.call_count == 0, result
    assert result.startswith("WAITING") and attempted == [head, head], (result, attempted)
    assert review_log.opus_pass(pr, head, R.RUNS), head

R.remote.start.assert_not_called()
R.agent.assert_not_called()
assert "main-merge: no re-review" in (R.RUNS / "17" / "run.log").read_text()
print("ok #4611 merge resume uses the previous Opus PASS")
