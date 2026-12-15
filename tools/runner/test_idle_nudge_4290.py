# #4290: the orchestrator idle nudge is sent only for a PR that needs the orchestrator now.
# python tools/runner/test_idle_nudge_4290.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys, time; sys.argv.append("--dry-run")
import runner as r
import watchdog as W

NOW = 1_800_000_000
def pr(n, **k):
    d = {"number": n, "isDraft": False, "labels": [], "autoMergeRequest": None, "headRefName": f"lane/{n}", "headRefOid": "h%d" % n, "body": "",
         "statusCheckRollup": [{"conclusion": "SUCCESS", "status": "COMPLETED", "name": "t"}],
         "updatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 3600)), "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 7200))}
    d.update(k); return d

prs = [pr(1), pr(2), pr(3, labels=[{"name": "owner-merge"}])]
# baseline: PR 1 and 2 wait for a review (PR 3 waits only for the owner)
assert W.waiting_reviews(prs, NOW) == [1, 2], W.waiting_reviews(prs, NOW)

# a review window (review-<n>) is live for issue 2: that review is already running
ts = [{"name": "review-2", "state": "live"}, {"name": "review-1", "state": "gone"}]
assert W.review_running(prs, ts) == {2}, W.review_running(prs, ts)
assert W.review_running(prs, []) == set()
# cloud PR whose body says Fixes #2, review window of issue 2
p2 = pr(9, headRefName="claude/x", body="Fixes igalgerman/oren_study#2")
assert W.review_running([p2], ts) == {9}, W.review_running([p2], ts)

# the idle-nudge list leaves out: owner-only, a review already running
assert W.nudge_list(prs, NOW, set(), review_running=W.review_running(prs, ts)) == [1]
print("ok #4290 idle nudge skips owner-only PRs and reviews already running")
