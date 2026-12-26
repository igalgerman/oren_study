"""#3902: follow-ups of PR #3901 (review log + resume at merge).
1. pass_on_head returns the LATEST review verdict of the head: PASS then FIX on one head is no PASS.
2. resume_of: a head with a logged PASS and a `TEST: FAIL` resumes at fix, not at merge.
3. resume_of: the verdict made from the log names its source and carries the reviewer's TEST level when it was logged.
6. watchdog #364 (net_due) and the gap review start no review for a head whose PASS is in the log.
Run: python3 tools/runner/test_3902_review_log_followups.py"""
import os, sys, json, tempfile, time
from pathlib import Path
os.environ["RUNNER_RUNS"] = RUNS = tempfile.mkdtemp(prefix="runs-3902-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import review_log as RL, runner as R

H1, H2 = "a" * 40, "b" * 40
def fresh(): return tempfile.mkdtemp(prefix="rl-3902-")

# 1. PASS then FIX on the same head: no PASS on the head; FIX then PASS: the PASS
d = fresh()
RL.record(10, H1, "opus", "medium", "review", "pass", d)
assert RL.pass_on_head(10, H1, d) == "pass"
RL.record(10, H1, "opus", "medium", "rereview", "fix", d)
assert RL.pass_on_head(10, H1, d) == "", "a later FIX on the head wins"
RL.record(10, H1, "opus", "medium", "rereview", "notes", d)
assert RL.pass_on_head(10, H1, d) == "notes"
RL.record(10, H1, "opus", "medium", "approver", "approve", d)
assert RL.pass_on_head(10, H1, d) == "notes", "an approver row is no review verdict"
assert RL.pass_on_head(10, H2, d) == "" and RL.pass_on_head(11, H1, d) == ""
print("ok 1 pass_on_head: the latest review verdict of the head")

# 2 + 3. resume_of on a head with a logged PASS (R.RUNS is this test's folder)
R.RUNS = Path(RUNS)
RL.record(20, H1, "opus", "medium", "review", "pass", RUNS, level="T1")
step, v = R.resume_of({"pr": 20, "sha": H1, "mergeable": "MERGEABLE", "verdict": "", "test": ""})
assert step == "merge" and v.splitlines()[0].startswith("VERDICT: PASS") and "review log" in v and H1[:7] in v, v
import tester
assert tester.parse_level(v) == "T1", ("the reviewer's TEST level is kept", v)
assert RL.rows(RUNS)[-1].get("level") == "T1"
RL.record(21, H1, "opus", "medium", "review", "notes", RUNS)
step, v = R.resume_of({"pr": 21, "sha": H1, "mergeable": "MERGEABLE", "verdict": "", "test": ""})
assert step == "merge" and v.startswith("VERDICT: PASS-NOTES") and "TEST:" not in v, v
step, v = R.resume_of({"pr": 20, "sha": H1, "mergeable": "MERGEABLE", "verdict": "", "test": "TEST: FAIL the button does nothing"})
assert step == "fix" and v.startswith("VERDICT: FIX tester"), (step, v)
print("ok 2+3 resume_of: TEST: FAIL goes to fix; the log verdict names its source and level")

# record_review passes the level from the reviewer's text
R.record_review(22, H2, {"model": "opus", "effort": "high"}, "review", "pass", review="VERDICT: PASS\nTEST: T0")
assert RL.rows(RUNS)[-1]["level"] == "T0", RL.rows(RUNS)[-1]
R.record_review(23, H2, {"model": "opus", "effort": "high"}, "review", "pass", review="VERDICT: PASS")
assert "level" not in RL.rows(RUNS)[-1], "no TEST line: no level (never the T2 default)"
print("ok record_review logs the reviewer's TEST level")

# 6a. net_due: a quiet PR whose head has a logged PASS is not sent back to review
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
NOW = time.time(); old = iso(NOW - 3 * 3600)
pj = {"number": 30, "state": "OPEN", "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": H2, "createdAt": old,
      "commits": [{"committedDate": old}], "comments": []}
assert R.net_due(pj, "start", NOW), "quiet, no verdict, nothing logged: the safety net resumes at review"
RL.record(30, H2, "opus", "medium", "review", "pass", RUNS)
assert not R.net_due(pj, "start", NOW), "the head's PASS is in the review log: no second review"
print("ok 6a net_due reads the review log")

# 6b. the gap review: a green PR whose head has a logged PASS gets no review start
import watchdog as W
ok = [dict(name="build", conclusion="SUCCESS", status="COMPLETED")]
pr = dict(number=31, isDraft=False, labels=[], autoMergeRequest=None, statusCheckRollup=ok, updatedAt="2026-12-01T00:00:00Z", createdAt="2026-12-01T00:00:00Z",
          headRefName="lane/131", headRefOid=H1, body="Fixes #131", comments=[], commits=[{"committedDate": "2026-12-01T00:00:00Z"}])
RL.record(31, H1, "opus", "medium", "review", "pass", RUNS)
launched = []
sv = W.R.gh, W.alarm, W.windows, W.locked_issues, W._pl_read, W.log, W.R.skip_model_run, W.R.RUNS
W.R.gh = lambda *a, **k: (0, "[]"); W.alarm = lambda *a, **k: None; W.windows = lambda: []; W.locked_issues = lambda: set()
W._pl_read = lambda fields: (0, json.dumps([pr])); W.log = lambda *a, **k: None; W.R.skip_model_run = lambda *a, **k: ""; W.R.RUNS = Path(RUNS)
try:
    W.review_gap_tick(now=1e10, ts=[], launch=lambda *a, **k: launched.append(a) or {"ok": True}, seen_path=Path(fresh()) / "seen.json")
    assert launched == [], "a logged PASS head gets no gap review"
finally: W.R.gh, W.alarm, W.windows, W.locked_issues, W._pl_read, W.log, W.R.skip_model_run, W.R.RUNS = sv
print("ok 6b review_gap_tick reads the review log")
# 7. #5927: a later FIX on the same head cancels an earlier PASS; FIX then PASS counts
import review_cut
H7 = "7" * 40
RL.record(70, H7, "opus", "medium", "review", "pass", RUNS)
assert RL.opus_pass(70, H7, RUNS)
RL.record(70, H7, "opus", "medium", "review", "none", RUNS)
assert RL.opus_pass(70, H7, RUNS), "a `none` row (the wait ended without a verdict) changes nothing"
RL.record(70, H7, "sonnet", "medium", "rereview", "fix", RUNS)
assert not RL.opus_pass(70, H7, RUNS) and review_cut.skip_head(70, H7, RUNS, {"review_cut": True}, lambda: None, "origin/main") == "", "PASS then FIX: not passed"
assert RL.last_opus_pass_head(70, RUNS) == ""
RL.record(70, H7, "opus", "medium", "review", "pass", RUNS)
assert RL.opus_pass(70, H7, RUNS), "FIX then PASS: passed"
H8 = "8" * 40
RL.record(70, H8, "opus", "medium", "rereview", "fix", RUNS)
assert not RL.carry(70, H7, H8, RUNS) and not RL.opus_pass(70, H8, RUNS), "a carried PASS never cancels the new head's own FIX"
print("ok 7 the latest verdict on a head wins")
print("OK test_3902_review_log_followups")
