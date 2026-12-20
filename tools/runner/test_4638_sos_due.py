"""#4638 (fix round): the stall alarm's stall_counts must not read GitHub live per blocked ready issue (fix_due_lookup -> resume_lookup = pr list + pr view + issue view each).
The live gh calls of one stall_counts do not grow with the number of ready issues blocked behind an open one.
Run: python3 tools/runner/test_4638_sos_due.py"""
import os, tempfile, json; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import fakegh
rec = os.path.join(tempfile.mkdtemp(prefix="rec-"), "gh.jsonl")
fakegh.install(record=rec)
import sys
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R

def issues(k):
    base = {"number": 1, "labels": ["in-progress"], "createdAt": "2026-12-01T00:00:00Z", "updatedAt": "2026-12-01T00:00:00Z", "title": "blocker", "body": "## Acceptance\n- [ ] x", "author": {"login": "igalgerman"}, "comments": []}
    ready = [{**base, "number": 10 + n, "labels": ["ready-for-agent", "pack"], "title": f"t{n}", "body": "## Acceptance\n- [ ] x\n\nBlocked by: #1"} for n in range(k)]
    return [base] + ready
def calls(k):
    R._DUE_CACHE.clear()
    if os.path.exists(rec): os.remove(rec)
    R.stall_counts(issues(k), None)
    return len(open(rec).read().splitlines()) if os.path.exists(rec) else 0
a, b = calls(3), calls(40)
assert a == 0 and b == 0, "the stall alarm reads no PR state live per blocked issue (cache only)"
assert b <= a, f"live gh reads grow with blocked ready issues: {a} for 3, {b} for 40"
print("ok #4638 stall_counts: live reads do not grow", a, b)
