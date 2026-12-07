"""#2879: fewer repeat reviews. Delta re-review prompt, carry of an unchanged review, first-FIX reasons, no-test pre-check, re-reviews per merged issue.
Run: python3 tools/runner/test_rereview.py"""
import os, tempfile, subprocess, sys
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.argv.append("--dry-run")
import rereview as RR, review_log as RL, causes, precheck as P, runner as R

# 1. delta re-review: reads only the commits since the last reviewed head; only show stoppers block; unreadable delta = full review
t = RR.delta_text("a" * 40, "b" * 40, "o/r", "VERDICT: FIX x")
assert "a" * 7 in t and "compare/" + "a" * 40 + "..." + "b" * 40 in t and "VERDICT: FIX x" in t
for w in ("wrong behaviour", "data loss", "secrets", "privacy", "money", "weakened gate", "broken test", "broken build", "full review"): assert w in t, w
assert RR.delta_text("", "b" * 40, "o/r", "x") == "", "no earlier reviewed head: the full review stays"
assert RR.delta_text("a" * 40, "a" * 40, "o/r", "x") == ""
assert "show stopper" in R.rereview_prompt(7, 3, "a" * 40, "b" * 40) and "full review" in R.rereview_prompt(7, 3, "a" * 40, "b" * 40)

# 2. carry: PR's own changed lines identical (main merge, rebuild, precheck fix) -> carried; any difference -> not
repo = Path(tempfile.mkdtemp(prefix="rr-")); 
def g(*a):
    p = subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True); assert p.returncode == 0, (a, p.stderr); return p.stdout.strip()
def git(a): p = subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True); return p.returncode, p.stdout
def w(n, s): (repo / n).parent.mkdir(parents=True, exist_ok=True); (repo / n).write_text(s)
def c(m): g("add", "-A"); g("commit", "-qm", m); return g("rev-parse", "HEAD")
g("init", "-q", "-b", "main"); g("config", "user.email", "t@t"); g("config", "user.name", "t")
w("a.txt", "1\n2\n3\n"); w("oren2/index.html", "built v1\n"); c("m0")
g("checkout", "-qb", "lane"); w("lane.py", "x = 1\n"); old = c("A")
g("checkout", "-q", "main"); w("b.txt", "main\n"); m1 = c("m1")
g("checkout", "-q", "lane"); g("merge", "-q", "--no-edit", "main"); merged = g("rev-parse", "HEAD")
assert RR.own_lines_same(git, old, merged, "main"), "main merge: same own lines"
w("oren2/index.html", "built v2\n"); rebuilt = c("rebuild")
assert RR.own_lines_same(git, old, rebuilt, "main"), "a rebuilt output is not the PR's own lines"
w("lane.py", "x = 2\n"); edited = c("edit")
assert not RR.own_lines_same(git, old, edited, "main"), "one changed line = review"
w("lane2.py", "y\n"); extra = c("extra file")
assert not RR.own_lines_same(git, old, extra, "main")
assert not RR.own_lines_same(lambda a: (1, ""), old, merged, "main"), "unreadable = review"
# the carry itself writes the row (owner merge OK is never carried here)
runs = tempfile.mkdtemp(); RL.record(5, old, "claude-opus-4", "high", "review", "pass", runs=runs)
assert RR.carry_if_same(git, 5, old, merged, "main", runs=runs) and RL.opus_pass(5, merged, runs)
assert not RR.carry_if_same(git, 5, old, edited, "main", runs=runs) and not RL.opus_pass(5, edited, runs)
import inspect; assert "merge_ok" not in inspect.getsource(RR), "carries the review only, never an owner merge OK"

# 3. first-FIX reasons with counts
ev = [{"issue": 1, "event": "review_fix", "tags": ["spec_miss"], "ts": 1}, {"issue": 1, "event": "review_fix", "tags": ["test_missing"], "ts": 2},
      {"issue": 2, "event": "review_fix", "tags": ["spec_miss", "test_missing"], "ts": 3}, {"issue": 3, "event": "review_fix", "tags": [], "sent": "precheck", "ts": 4}]
assert causes.first_fix_reasons(ev) == "spec_miss 2, precheck 1, test_missing 1", causes.first_fix_reasons(ev)
assert causes.first_fix_reasons([]) == "none"

# 4. pre-check: code change without any test file is bounced before the review
def f(p): return {"path": p, "additions": 5, "deletions": 0}
base = {"isDraft": False, "labels": [], "body": "Fixes #7", "files": [f("tools/runner/x.py")], "statusCheckRollup": []}
assert any("no test" in x for x in P.check(base, 7))
assert not any("no test" in x for x in P.check({**base, "files": [f("tools/runner/x.py"), f("tools/runner/test_x.py")]}, 7))
assert not any("no test" in x for x in P.check({**base, "files": [f("docs/a.md")]}, 7)), "docs need no test"

# 5. re-reviews per merged issue, counted from the review log (a carried head is no review run)
runs = tempfile.mkdtemp()
RL.record(1, "h1", "opus", "high", "review", "fix", runs=runs); RL.record(1, "h2", "opus", "high", "rereview", "pass", runs=runs)
RL.record(2, "h3", "opus", "high", "review", "pass", runs=runs); RL.record(2, "h4", "opus", "high", "review", "pass", runs=runs); RL._mark_carried(2, "h4", "h3", runs)
assert RR.rereviews_per_issue(runs=runs) == (1, 2, 0.5), RR.rereviews_per_issue(runs=runs)
print("test_rereview OK")
