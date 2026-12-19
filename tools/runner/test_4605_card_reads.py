"""#4605: retire pass reads each open merge-OK card's PR comments and body at most once per loop, keyed (repo, pr).
Run: python3 tools/runner/test_4605_card_reads.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import json, sys
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, merge_ok as M

reads = []
cur = ["o/infra"]
R.cur_repo = lambda: cur[0]
def gh(*a, **kw):
    if a[:2] == ("pr", "view"):
        reads.append((cur[0], a[2], a[4]))
        return 0, json.dumps({"comments": [], "body": f"Fixes #9 {cur[0]}"})
    return 0, "[]"
R.gh = gh
code = "abc"
R._approver_code = lambda pr, sha, issues: code
R._approver_refused = lambda pr, sha, issues: type("P", (), {"exists": lambda s: False})()
class St:
    st_mtime = 0
R._approver_mark = lambda pr, sha, issues: type("P", (), {"stat": lambda s: St()})()
import review_log, approver
review_log.rows = lambda runs: [{"pr": 7, "head": "h", "kind": "approver"}, {"pr": 7, "head": "h", "kind": "approver"}]
approver.approval_state = lambda *a, **k: "working"

# stuck check twice + rejected-check twice for one card -> comments once, body once
with M.pass_reads():
    for _ in range(2):
        R._approver_stuck(7, "h", [9])
        M.approver_rejected(7, "h")
assert sorted(reads) == [("o/infra", "7", "body"), ("o/infra", "7", "comments")], ("each read once", reads)

# same PR number in two repos: separate reads, each once
reads.clear()
with M.pass_reads():
    for repo in ("o/infra", "o/game", "o/infra", "o/game"):
        cur[0] = repo
        R._approver_stuck(7, "h", [9]); M.approver_rejected(7, "h")
assert sorted(reads) == sorted([(r, "7", f) for r in ("o/infra", "o/game") for f in ("body", "comments")]), reads

# outside a pass: live every time, nothing kept
reads.clear(); cur[0] = "o/infra"
R._approver_stuck(7, "h", [9]); R._approver_stuck(7, "h", [9]); M.approver_rejected(7, "h"); M.approver_rejected(7, "h")
assert len(reads) == 6, reads   # 2 stuck + 2 x (body + stuck comments)
with M.pass_reads(): pass
reads.clear(); R._approver_stuck(7, "h", [9]); assert len(reads) == 1, "no stale cache between passes"
print("ok #4605 card reads")
