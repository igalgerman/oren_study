#!/usr/bin/env python3
"""#2893: only the newest run per (workflow, check name) counts; an older CANCELLED copy must not block a green head."""
import os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import merge_rules as MR

def run(name, conclusion, started, wf="ci"):
    return {"__typename": "CheckRun", "name": name, "workflowName": wf, "status": "COMPLETED", "conclusion": conclusion, "startedAt": started}

other = run("test", "SUCCESS", "2030-01-01T00:00:00Z")
old_cancel = run("bench", "CANCELLED", "2030-01-01T00:01:00Z")
new_ok = run("bench", "SUCCESS", "2030-01-01T00:05:00Z")
# older CANCELLED + newer SUCCESS = green, in either list order
assert MR.rollup_green([other, old_cancel, new_ok])
assert MR.rollup_green([other, new_ok, old_cancel])
assert MR.green({"statusCheckRollup": [other, old_cancel, new_ok]})
# the newest run CANCELLED / FAILURE = not green
assert not MR.rollup_green([other, new_ok, run("bench", "CANCELLED", "2030-01-01T00:09:00Z")])
assert not MR.rollup_green([other, old_cancel, run("bench", "FAILURE", "2030-01-01T00:09:00Z")])
assert not MR.rollup_green([other, run("bench", "SUCCESS", "2030-01-01T00:01:00Z"), run("bench", "FAILURE", "2030-01-01T00:05:00Z")])
# same name in another workflow is another check
assert not MR.rollup_green([other, new_ok, run("bench", "FAILURE", "2030-01-01T00:09:00Z", wf="other")])

# the merge-OK sweep uses the same rule
import runner as R
H = "a" * 40
pr = {"number": 2876, "title": "t", "labels": [{"name": "owner-merge"}], "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": H,
      "body": "Fixes #5", "statusCheckRollup": [other, old_cancel, new_ok], "files": [{"path": "tools/x.py"}],
      "commits": [{"committedDate": "2030-01-01T00:00:00Z"}],
      "comments": [{"body": f"review head {H[:7]}\nTEST: T0\nVERDICT: PASS-NOTES", "createdAt": "2030-01-02T00:00:00Z", "author": {"login": "igalgerman"}}]}
post = lambda p, sha, issues, title, verdict: "url"
assert R.merge_ok_sweep([pr], post=post, issue_labels=lambda n: [], first=lambda pr, labels: "") == [2876]
pr["statusCheckRollup"] = [other, new_ok, run("bench", "CANCELLED", "2030-01-01T00:09:00Z")]
assert R.merge_ok_sweep([pr], post=post, issue_labels=lambda n: [], first=lambda pr, labels: "") == []
print("ok #2893 newest run per check")
