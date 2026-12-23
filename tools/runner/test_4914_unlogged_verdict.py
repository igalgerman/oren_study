"""#4914: the review gap check counts a PASS / PASS-NOTES verdict as reviewed only when review_log has a row for that exact head.
Pure functions only (no tick, no gh, no messages). Run: python3 tools/runner/test_4914_unlogged_verdict.py"""
import os, sys, tempfile, calendar
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, review_log
W.log = lambda m: None

runs = tempfile.mkdtemp(prefix="rl-4914-")
review_log.record(10, "h10", "opus", "medium", "review", "pass", runs=runs)
review_log.record(13, "old13", "opus", "medium", "review", "pass", runs=runs)
assert review_log.logged(10, "h10", runs) and not review_log.logged(10, "other", runs) and not review_log.logged(11, "h10", runs)
assert not review_log.logged(10, "", runs)
logged = lambda pr, h: review_log.logged(pr, h, runs)

now = calendar.timegm((2026, 12, 20, 10, 0, 0, 0, 0, 0))
green = [{"conclusion": "SUCCESS"}]
cm = [{"committedDate": "2026-12-20T09:40:00Z"}]
def pr(n, head, body):
    return dict(number=n, statusCheckRollup=green, updatedAt="2026-12-20T09:50:00Z", headRefName=f"lane/{n}", headRefOid=head, commits=cm,
                comments=[{"body": body, "createdAt": "2026-12-20T09:50:00Z"}])
prs = [pr(10, "h10", "VERDICT: PASS"),                    # logged PASS on this head: reviewed
       pr(11, "h11", "**VERDICT:** PASS-NOTES\nlocal sub-agent review"),   # unlogged PASS-NOTES: not reviewed
       pr(12, "h12", "VERDICT: FIX\n1. pre-check"),       # FIX (pre-check bounce), not logged: reviewed as before
       pr(13, "h13", "VERDICT: PASS"),                    # PASS logged only for an older head: not reviewed
       pr(14, "", "VERDICT: PASS")]                       # head unknown: as before
got = W.unreviewed_green(prs, now, logged=logged)
assert got == [(11, 11, "h11"), (13, 13, "h13")], got
assert W.unreviewed_green(prs, now) == [], "no log check: every VERDICT counts, as before"
print("ok #4914 unlogged PASS verdict is no review")
