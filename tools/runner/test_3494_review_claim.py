"""#3494: ONE review start per PR head. Two starters (the process() review and the watchdog gap review) can reach the same head within a minute, before the first verdict
is logged; the first takes a claim (key = PR + head sha), the second sees it and starts nothing. A new head is a new key; a dead claim (no verdict) frees itself.
Run: python3 tools/runner/test_3494_review_claim.py"""
import os, tempfile, json, sys
os.environ["RUNNER_RUNS"] = RUNS = tempfile.mkdtemp(prefix="runs-3494-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.argv.append("--dry-run")
import review_claim as C

H1, H2 = "a" * 40, "b" * 40
take = lambda pr, head, who, now=None: C.take(RUNS, pr, head, "", who, now=now)[0]      # no diff: keyed by the head
# 1. two starts for one head: only the first gets it, also the same owner again (#5578)
assert take(77, H1, "run-5", 1000.0) == "go"
assert take(77, H1, "gap", 1001.0) == "held", "second start of the same head: no review"
assert take(77, H1, "run-5", 1002.0) == "held", "a claim exists: no second session"
# 2. a new head is reviewed; another PR is independent
assert take(77, H2, "gap", 1003.0) == "go", "a new commit is a new head"
assert take(78, H1, "gap", 1004.0) == "go"
# 3. a released claim (the review ended with no verdict) lets the head be reviewed again; release by a stranger changes nothing
assert C.release(RUNS, 77, H1, "gap") is False and take(77, H1, "gap", 1005.0) == "held"
assert C.release(RUNS, 77, H1, "run-5") is True and take(77, H1, "gap", 1006.0) == "go"
# 4. a claim older than the review timeout is dead: the next start takes it
assert take(77, H2, "run-9", 1003.0 + C.TTL_S - 1) == "held"
assert take(77, H2, "run-9", 1003.0 + C.TTL_S + 1) == "go"
# 5. a bad folder or name never raises: the review runs (fail open)
assert C.take("/proc/nope/x", 1, H1, "", "x")[0] == "go" and take(1, "", "x") == "go"
# 6. the watchdog gap review: a head claimed by a running review is not launched again; a free head is, and then holds the claim for the process() run
import watchdog as W
ok = [dict(name="build", conclusion="SUCCESS", status="COMPLETED")]
pr = dict(number=900, isDraft=False, labels=[], autoMergeRequest=None, statusCheckRollup=ok, updatedAt="2026-12-01T00:00:00Z", createdAt="2026-12-01T00:00:00Z",
          headRefName="lane/90", headRefOid=H1, body="Fixes #90", comments=[], commits=[{"committedDate": "2026-12-01T00:00:00Z"}])
launched, logged = [], []
sv = W.R.gh, W.alarm, W.windows, W.locked_issues, W._pl_read, W.log, W.R.skip_model_run, W.R.RUNS
W.R.pr_diff = lambda p: ""
W.R.gh = lambda *a, **k: (0, "[]"); W.alarm = lambda *a, **k: None; W.windows = lambda: []; W.locked_issues = lambda: set()
W._pl_read = lambda fields: (0, json.dumps([pr])); W.log = lambda t, *a, **k: logged.append(t); W.R.skip_model_run = lambda *a, **k: ""; W.R.RUNS = Path(RUNS)
d = Path(tempfile.mkdtemp())
try:
    assert take(900, H1, "run-90") == "go"      # the process() review of issue 90 started first
    W.review_gap_tick(now=1e10, ts=[], launch=lambda *a, **k: launched.append(a) or {"ok": True}, seen_path=d / "seen1.json")
    assert launched == [] and any("3494" in t and "claimed" in t for t in logged), (launched, logged)
    pr["headRefOid"] = H2
    W.review_gap_tick(now=1e10, ts=[], launch=lambda *a, **k: launched.append(a) or {"ok": True}, seen_path=d / "seen2.json")
    assert len(launched) == 1, "a head nobody reviews gets its one gap review"
    assert take(900, H2, "run-90") == "held", "the gap review holds the claim: a later process() review of that head does not start a second one"
finally: W.R.gh, W.alarm, W.windows, W.locked_issues, W._pl_read, W.log, W.R.skip_model_run, W.R.RUNS = sv
# 7. runner.process(), resume and hand starts: test_5578_review_claim.py
print("OK test_3494_review_claim")
