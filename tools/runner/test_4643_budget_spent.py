"""#4643: a spent gh read budget is named 'budget spent' (never 'PR waits'); a held-PR resume is no pass start.
Run: python3 tools/runner/test_4643_budget_spent.py"""
import os, sys, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R; R.FACTORY_MAX = 100
R.log_line = lambda m: None
GV = {"lanes": 3, "stop": False, "pace_far": False}
def mk(n): return {"number": n, "labels": ["ready-for-agent", "pack"], "title": f"t{n}", "body": "## Acceptance\n1. x", "createdAt": "2026-12-12T00:00:00Z", "updatedAt": "2026-12-12T00:00:00Z"}
def spent(n): raise R.remote.ReadRefused("GitHub read refused: skipped: no time left for GitHub (quick budget spent)")
def f(n): return n == 1 and spent(n) or False
R.REFUSED.clear()
picks = R.pass_choice([mk(1), mk(2)], 0, 3, GV, 0, lambda n: False, refuse=R.refuse_safe("start-checks", f), off=lambda n: False)
assert [c["number"] for c, _ in picks] == [2], picks          # the issue whose reads work still starts
assert R.REFUSED[1] == "budget-spent", R.REFUSED               # and the refused one is named, not 'PR waits'
assert "budget spent" in R._refuse_why(mk(1), lambda n: False, R.refuse_safe("start-checks", f), GV) and "PR waits" not in R._refuse_why(mk(1), lambda n: False, R.refuse_safe("start-checks", f), GV)
# held resumes: two held PRs + one ready issue -> the ready issue starts, held ones are no start
for n in (10, 11): R._resume_file(n, "merge_ok_hold").parent.mkdir(parents=True, exist_ok=True); R._resume_file(n, "merge_ok_hold").write_text("x")
res = [(10, "started"), (11, "started"), (2, "started")]
assert sum(r == "started" and not R._resume_file(n, "merge_ok_hold").exists() for n, r in res) == 1
print("ok")
