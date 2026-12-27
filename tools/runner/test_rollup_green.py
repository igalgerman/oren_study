#!/usr/bin/env python3
"""#2805: one rule decides a green statusCheckRollup; a commit status (`state`, no conclusion/status) counts."""
import os, re, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import merge_rules as MR

run = {"__typename": "CheckRun", "name": "t", "status": "COMPLETED", "conclusion": "SUCCESS"}
ok_st = {"__typename": "StatusContext", "context": "tests-tree", "state": "SUCCESS"}
assert MR.rollup_green([run, ok_st])                                             # check runs plus a SUCCESS commit status
assert not MR.rollup_green([run, {**ok_st, "state": "FAILURE"}])
assert not MR.rollup_green([run, {**ok_st, "state": "PENDING"}])
assert not MR.rollup_green([run, {**ok_st, "state": "ERROR"}])
assert not MR.rollup_green([]) and not MR.rollup_green(None)                      # empty = not green
assert not MR.rollup_green([{"status": "IN_PROGRESS", "conclusion": ""}])
assert MR.green({"statusCheckRollup": [run, ok_st]}) and not MR.green({"statusCheckRollup": [run, {**ok_st, "state": "PENDING"}]})

# the sweep asks for an owner-merge PR whose rollup holds a SUCCESS commit status
import runner as R
H = "a" * 40
pr = {"number": 2776, "title": "t", "labels": [{"name": "owner-merge"}], "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": H,
      "body": "Fixes #5", "statusCheckRollup": [{"conclusion": "SUCCESS"}, ok_st], "files": [{"path": "tools/x.py"}],
      "commits": [{"committedDate": "2030-01-01T00:00:00Z"}],
      "comments": [{"body": f"review head {H[:7]}\nTEST: T0\nVERDICT: PASS", "createdAt": "2030-01-02T00:00:00Z", "author": {"login": "igalgerman"}}]}
asked = []
post = lambda p, sha, issues, title, verdict: asked.append(p) or "url"
assert R.merge_ok_sweep([pr], post=post, issue_labels=lambda n: [], first=lambda pr, labels: "") == [2776], asked
pr["statusCheckRollup"] = [{"conclusion": "SUCCESS"}, {**ok_st, "state": "PENDING"}]
assert R.merge_ok_sweep([pr], post=post, issue_labels=lambda n: [], first=lambda pr, labels: "") == []

# no new copy of the old expression
OLD = re.compile(r'\(\s*\w+\.get\("conclusion"\)\s+or\s+\w+\.get\("status"\)\s*\)\s+(not\s+)?in\s*\(\s*"SUCCESS"')
bad = [str(f.name) for f in Path(__file__).parent.glob("*.py") if not f.name.startswith("test_") and OLD.search(f.read_text())]
assert not bad, f"use merge_rules.check_ok / rollup_green: {bad}"
print("ok #2805 rollup green")
