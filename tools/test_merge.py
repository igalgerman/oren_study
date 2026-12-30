"""#6041: hand merges enforce the review and tester requirements for the pinned head."""
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.path.insert(0, str(Path(__file__).resolve().parent / "runner"))
sys.argv.append("--dry-run")

import merge as MG
import runner as R
from fakegh import main_ci_reply

HEAD = "a" * 40


def attempt(*, path="tools/x.py", review="VERDICT: PASS", tier="T0", test=None,
            head=HEAD, readable=True, pending=False):
    comments = []
    if review:
        comments.append((f"TEST: {tier}\n{review}", "10"))
    if test:
        comments.append((test, "11"))
    pr = {
        "number": 7, "headRefOid": head, "state": "OPEN", "mergeable": "MERGEABLE",
        "commits": [{"committedDate": "2030-01-01T01:00:00Z"}],
        "comments": [{"body": body, "createdAt": f"2030-01-01T{hour}:00:00Z",
                      "author": {"login": "igalgerman"}} for body, hour in comments],
        "files": [{"path": path}], "autoMergeRequest": None,
        "statusCheckRollup": [{"name": "tests", "status": "IN_PROGRESS" if pending else "COMPLETED",
                               "conclusion": "" if pending else "SUCCESS"}],
    }
    merges = []

    def fake_gh(*args):
        if reply := main_ci_reply(args):
            return reply
        if args[:2] == ("pr", "view"):
            if not readable and args[-1] == MG.PR_FIELDS:
                return 1, "HTTP 502"
            return 0, json.dumps(pr)
        if args[:2] == ("pr", "diff"):
            return 0, f"diff --git a/{path} b/{path}\n+x = 1\n"
        if args[:2] == ("pr", "merge"):
            merges.append(args)
            return 0, ""
        raise AssertionError(args)

    with patch.object(R, "merge_block", return_value=""), patch.object(R, "OWNER_GATE_NOTE"):
        rc, line = MG.merge_pr("7", gh=fake_gh, sha=HEAD)
    return rc, line, merges


def refuses(reason, **options):
    rc, line, merges = attempt(**options)
    assert rc == 1 and reason in line and not merges, (rc, line, merges)


def merges(**options):
    rc, line, calls = attempt(**options)
    assert rc == 0 and calls == [("pr", "merge", "7", "--squash", "--match-head-commit", HEAD)], (rc, line, calls)


refuses("no review PASS", review=None)
refuses("no TEST: PASS", path="oren2/x.js", tier="T2")
merges(path="oren2/x.js", tier="T3", test="TEST: PASS")
merges()
refuses("cannot read the PR", readable=False)
refuses("head changed", head="b" * 40)
merges(pending=True)
print("OK test_merge #6041")
