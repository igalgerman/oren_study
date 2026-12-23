"""#4009 (review of PR #4007): a blocked task is "due" (fix_due) only for a red GATING check, the same rule as held_red (gate_checks).
A red non-gating check (a GAME PR's flaky `console`) never makes a blocked task due. Run: python3 tools/runner/test_4009_due_gate.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys
sys.argv.append("--dry-run")
import runner as R, repos

H = "a" * 40
def chk(name, concl): return {"name": name, "conclusion": concl, "status": "COMPLETED", "startedAt": "2030-01-01T00:00:00Z"}
base = {"number": 7, "mergeable": "MERGEABLE", "headRefOid": H, "commits": [{"committedDate": "2029-12-31T00:00:00Z"}], "comments": []}

# GAME mode: the PR lives in the GAME repo, whose only gate is `tests`
old_game, old_cur = repos.GAME, R.cur_repo
repos.GAME = "o/game"; R.cur_repo = lambda: "o/game"
try:
    only_console = R.pr_resume_info({**base, "statusCheckRollup": [chk("console", "FAILURE"), chk("tests", "SUCCESS")]})
    assert only_console["ci_red"] == [], only_console["ci_red"]
    assert R.fix_due(only_console) is False, "a red non-gating check must not make a blocked task due"
    gate_red = R.pr_resume_info({**base, "statusCheckRollup": [chk("console", "FAILURE"), chk("tests", "FAILURE")]})
    assert gate_red["ci_red"] == ["tests"] and R.fix_due(gate_red) is True, gate_red["ci_red"]
    # the INFRA repo (not GAME) keeps every check as a gate, as held_red does
    R.cur_repo = lambda: "o/infra"
    infra = R.pr_resume_info({**base, "statusCheckRollup": [chk("console", "FAILURE")]})
    assert infra["ci_red"] == ["console"] and R.fix_due(infra) is True
finally:
    repos.GAME, R.cur_repo = old_game, old_cur

# one-repo mode (no GAME): every check gates, unchanged
infra = R.pr_resume_info({**base, "statusCheckRollup": [chk("console", "FAILURE")]})
assert infra["ci_red"] == ["console"] and R.fix_due(infra) is True
print("ok 4009 due gate")
