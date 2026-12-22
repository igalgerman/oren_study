"""#2879: fewer repeat reviews. Delta re-review prompt, carry of an unchanged review, first-FIX reasons, no-test pre-check, re-reviews per merged issue.
Run: python3 tools/runner/test_rereview.py"""
import os, tempfile, subprocess, sys
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.argv.append("--dry-run")
import rereview as RR, review_log as RL, causes, precheck as P, runner as R

# 1. delta re-review: every route gets the runner-read delta; only show stoppers block; unreadable delta = a stated full review
t = RR.delta_text("a" * 40, "b" * 40, "PATCH-LINE", "VERDICT: FIX x")
assert "a" * 7 in t and "PATCH-LINE" in t and "VERDICT: FIX x" in t and "DELTA" in t
for w in ("wrong behaviour", "data loss", "secrets", "privacy", "money", "weakened gate", "broken test", "broken build"): assert w in t, w
assert RR.delta_text("", "b" * 40, "p", "x") == "", "no earlier model review: no delta text, the full review stays"
assert RR.delta_text("a" * 40, "a" * 40, "p", "x") == ""
assert "FULL REVIEW" in RR.delta_text("a" * 40, "b" * 40, None, "x"), "unreadable delta: full review, said in the comment"
assert RR.narrow("", "VERDICT: FIX pre-check") == "" and RR.narrow("a" * 40, "pts") == "pts", "a pre-check bounce never narrows the first model review"
plan = {"model": "opus", "effort": "high", "delta": t}
assert "PATCH-LINE" in R.remote_review_prompt(7, 3, "pts", plan) and "PATCH-LINE" in R.review_prompt(7, 3, "pts", plan), "remote + local agent"
import credit_review; R.credit_review.helper_py = lambda: "python3"
assert "PATCH-LINE" in R.api_review_prompt(7, 3, "pts", plan), "API credit lane"
assert "DELTA" not in R.remote_review_prompt(7, 3, "", {"model": "opus", "effort": "high"}), "no delta key: full review"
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
# git_delta: only the lane's own commits since the reviewed head (a merge of main by its hand edits only); not an ancestor / empty = None
d0 = RR.git_delta(git, old, edited, "main")
assert d0 and "x = 2" in d0 and "main" not in d0.replace("main\n", "") .replace("Merge branch 'main'", ""), d0
assert RR.git_delta(git, edited, old, "main") is None, "history went backwards = full review"
assert RR.git_delta(git, old, merged, "main") is None, "a clean merge of main has no hand edits = nothing to read (full review, never a guess)"
assert RR.git_delta(git, old, edited, "main", cap=5) is None, "too big = full review"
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
# 6. #2901: a pre-check bounce after a model FIX must not narrow the next review to the pre-check points; a narrowed PASS needs an earlier FULL model review
assert RR.track("", "", {}, "A", "pre-check points") == ("", ""), "a pre-check bounce (no model ran) records nothing"
ms, mr = RR.track("", "", {"model": "opus"}, "A", "model points")
assert (ms, mr) == ("A", "model points")
assert RR.track(ms, mr, {}, "B", "pre-check points") == ("A", "model points"), "pre-check text never replaces the model's points"
assert RR.narrow(*RR.track("", "", {}, "A", "pre-check points")) == "", "only pre-check bounces so far: the first real review is full"
runs = tempfile.mkdtemp()
RL.record(9, "n1", "opus", "high", "review", "pass", runs=runs, narrow=True)
assert not RL.opus_pass(9, "n1", runs), "a narrowed PASS with no earlier full model review does not count"
RL.record(8, "f1", "opus", "high", "review", "fix", runs=runs); RL.record(8, "n2", "opus", "high", "review", "pass", runs=runs, narrow=True)
assert RL.opus_pass(8, "n2", runs), "a narrowed PASS after a full review counts"
RL.record(7, "f1", "opus", "high", "review", "fix", runs=runs, narrow=True); RL.record(7, "n2", "opus", "high", "review", "pass", runs=runs, narrow=True)
assert not RL.opus_pass(7, "n2", runs), "a narrowed FIX is no full review"
# 7. #2950: a remote run has no worktree folder: git runs in a folder that exists (the checkout), never raises NotADirectoryError
_missing = os.path.join(tempfile.mkdtemp(), "no-such-worktree")
assert RR.git_cwd(_missing, str(repo)) == str(repo), "missing worktree folder -> the fallback checkout"
assert RR.git_cwd(str(repo), "/else") == str(repo), "an existing worktree folder is kept"
assert RR.git_cwd(None, str(repo)) == str(repo)
assert os.path.isdir(RR.git_cwd(_missing, R.ROOT)), "the runner's checkout exists"
print("test_rereview OK")

# #4848: a later review of the same PR (a new run, after a resume or a PASS) narrows to the delta since the newest Opus-reviewed head; the 3rd+ review runs at medium
import json as _j
_d = tempfile.mkdtemp(prefix="runs-4848-")
A_, B_, C_, D_ = "a" * 40, "b" * 40, "c" * 40, "d" * 40
assert RR.seed_head(9, B_, _d) == "" and RR.repeat_count(9, _d) == 0                      # no review yet: the first review stays full
RL.record(9, A_, "opus", "high", "review", "fix", _d, now=100)
RL.record(9, A_, "sonnet", "medium", "review", "pass", _d, now=110)                         # not Opus: no seed, no count
assert RR.seed_head(9, B_, _d) == A_ and RR.seed_head(9, A_, _d) == "" and RR.seed_head(8, B_, _d) == ""   # the current head itself / another PR: none
RL.record(9, B_, "opus", "medium", "rereview", "pass", _d, now=200)
assert RR.seed_head(9, C_, _d) == B_ and RR.repeat_count(9, _d) == 2
RL.carry(9, B_, C_, _d)                                                                     # a carried copy is no model run
assert RR.repeat_count(9, _d) == 2
assert RR.cap_effort(9, "high", _d) == "medium" and RR.cap_effort(9, "medium", _d) == "medium"   # 3rd review: medium
assert RR.cap_effort(9, "high", _d, stronger=True) == "high"                                # the #3675 same-blocker escalation keeps its rung
assert RR.cap_effort(10, "high", _d) == "high"                                              # a PR with fewer than 2 model reviews keeps its plan
assert RR.SEED_POINTS and "earlier" in RR.SEED_POINTS.lower()
print("ok #4848 seed head + repeat cap")
