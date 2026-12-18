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
# held resumes: two held PRs + one ready issue, a read budget of ONE lookup -> the fresh pick is checked first and starts; the held reads come after
for n in (10, 11): R._resume_file(n, "merge_ok_hold").parent.mkdir(parents=True, exist_ok=True); R._resume_file(n, "merge_ok_hold").write_text("x")
assert R._held_file(10) and R._held_file(11) and not R._held_file(2)
order = []
def counting(n): order.append(n); return False
R.REFUSED.clear()
picks = R.pass_choice([mk(10), mk(11), mk(2)], 0, 3, GV, 0, lambda n: False, refuse=counting, off=lambda n: False)
assert order[0] == 2, order                                    # the fresh pick's read comes before any held PR's read
assert 2 in [c["number"] for c, _ in picks], picks
# a budget that allows ONE read: the held ones are refused after the fresh pick was checked
budget = [1]
def one_read(n):
    if budget[0] < 1: spent(n)
    budget[0] -= 1; return False
R.REFUSED.clear()
picks = R.pass_choice([mk(10), mk(11), mk(2)], 0, 3, GV, 0, lambda n: False, refuse=R.refuse_safe("start-checks", one_read), off=lambda n: False)
assert 2 in [c["number"] for c, _ in picks] and R.REFUSED.get(10) == "budget-spent", (picks, R.REFUSED)
# ONE free slot, held PRs #10 and #11 sort before ready #2, a budget of one read: across rounds the fresh issue is read first and starts
GV1 = {**GV, "lanes": 1}
order, budget = [], [1]
def one_read_logged(n): order.append(n); return one_read(n)
R.REFUSED.clear()
picks = R.pass_choice([mk(10), mk(11), mk(2)], 0, 3, GV1, 0, lambda n: False, refuse=R.refuse_safe("start-checks", one_read_logged), off=lambda n: False)
assert order == [2], order                                     # no held read before (or after) the fresh pick that took the only slot
assert [c["number"] for c, _ in picks] == [2], (picks, R.REFUSED)
assert 2 not in R.REFUSED, R.REFUSED
# no fresh pick at all: the held PRs come back and still take the slot
order, budget = [], [5]
R.REFUSED.clear()
picks = R.pass_choice([mk(10), mk(11)], 0, 3, GV1, 0, lambda n: False, refuse=R.refuse_safe("start-checks", one_read_logged), off=lambda n: False)
assert [c["number"] for c, _ in picks] == [10], picks
# started count through run_pass's helper: held resumes are no start
assert R.started_count([(10, "started"), (11, "started"), (2, "started")], []) == 1
assert R.started_count([], [mk(10), mk(2)]) == 1
print("ok")
