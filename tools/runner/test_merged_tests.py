"""#1827 (3): the merge step runs the tools tests on the PR MERGED with main, not on the PR alone. Real temporary git repo: a PR that is green alone and red
merged. Run: python3 tools/runner/test_merged_tests.py"""
import os, subprocess, sys, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import merged_tests as MT

# ---- pure: which tests run ----
files = lambda *a: list(a)
exists = lambda p: p in {"tools/runner/test_foo.py", "tools/runner/test_bar.py", "tools/test_x.py", "tools/runner/foo.py"}
sel = MT.select(files("tools/runner/foo.py"), files("tools/runner/bar.py"), exists)
assert sel == ["tools/runner/test_bar.py", "tools/runner/test_foo.py"], sel                       # a changed module -> its test, from either side, sorted
assert MT.select(files("tools/test_x.py", "README.md"), [], exists) == ["tools/test_x.py"]       # a changed test file runs itself
assert MT.select(files("oren2/talents.js", "docs/a.md"), [], exists) == []                       # no tools file: nothing to run (game tests run in the game CI)
assert MT.select(files("tools/runner/test_gone.py"), [], exists) == []                           # a deleted test is not run
assert MT.select(files("tools/runner/test_foo.py", "tools/runner/foo.py"), [], exists) == ["tools/runner/test_foo.py"]   # no double
assert MT.touches_tools(files("tools/runner/foo.py")) and not MT.touches_tools(files("oren2/a.js", "docs/a.md"))

# ---- real git: green alone, red merged ----
def git(cwd, *a, check=True):
    p = subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=cwd, capture_output=True, text=True)
    assert p.returncode == 0 or not check, (a, p.stdout, p.stderr); return p.stdout.strip()
def write(root, rel, text): p = Path(root) / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8")
T = lambda expected: f"import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\nimport lib\nassert lib.f() == {expected}, lib.f()\nprint('ok')\n"
origin = tempfile.mkdtemp(prefix="mt-origin-"); git(origin, "init", "-q", "-b", "main")
write(origin, "tools/lib.py", "def f(): return 1\n"); write(origin, "tools/test_lib.py", T(1)); git(origin, "add", "-A"); git(origin, "commit", "-qm", "base")
base = git(origin, "rev-parse", "HEAD")
# the PR (branch pr): adds its own test, green alone against lib.f() == 1
git(origin, "checkout", "-qb", "pr"); write(origin, "tools/test_new.py", T(1)); git(origin, "add", "-A"); git(origin, "commit", "-qm", "pr")
pr_sha = git(origin, "rev-parse", "HEAD")
# main moves on: lib.f() becomes 2 and its own test follows (main is green)
git(origin, "checkout", "-q", "main"); write(origin, "tools/lib.py", "def f(): return 2\n"); write(origin, "tools/test_lib.py", T(2)); git(origin, "add", "-A"); git(origin, "commit", "-qm", "main moves")
checkout = tempfile.mkdtemp(prefix="mt-co-"); subprocess.run(["git", "clone", "-q", origin, checkout], check=True, capture_output=True)
subprocess.run(["git", "fetch", "-q", "origin", "pr"], cwd=checkout, check=True, capture_output=True)

# the PR alone is green (it passes against its own base) ...
alone = tempfile.mkdtemp(prefix="mt-alone-"); subprocess.run(["git", "clone", "-q", "-b", "pr", origin, alone], check=True, capture_output=True)
assert subprocess.run([sys.executable, "tools/test_new.py"], cwd=alone, capture_output=True).returncode == 0
# ... merged with main it is red: the merge step refuses it and names the test
why = MT.refusal(pr_sha, repo=checkout, base="origin/main")
assert why and "tools/test_new.py" in why and "merged with main" in why, why
assert MT.refusal(pr_sha, repo=checkout, base="origin/main", budget_s=0.0001, log=lambda m: None) == ""       # no time left = a notice, not a refusal
# the checkout itself is untouched (the merge happens in a temporary worktree that is removed)
assert git(checkout, "status", "--porcelain") == "" and "mt-wt" not in git(checkout, "worktree", "list")
# a PR whose tests still pass merged: no refusal
git(origin, "checkout", "-q", "pr"); write(origin, "tools/test_new.py", T(2)); git(origin, "add", "-A"); git(origin, "commit", "-qm", "pr fix")
git(origin, "checkout", "-q", "main"); subprocess.run(["git", "fetch", "-q", "origin", "pr"], cwd=checkout, check=True, capture_output=True)
subprocess.run(["git", "fetch", "-q", "origin", "main"], cwd=checkout, check=True, capture_output=True)
good = git(origin, "rev-parse", "pr")
assert MT.refusal(good, repo=checkout, base="origin/main") == "", MT.refusal(good, repo=checkout, base="origin/main")
# a PR that conflicts with main is not this check's business (the conflict rule says so): no refusal, no crash
git(origin, "checkout", "-q", "pr"); write(origin, "tools/lib.py", "def f(): return 3\n"); git(origin, "add", "-A"); git(origin, "commit", "-qm", "conflict")
subprocess.run(["git", "fetch", "-q", "origin", "pr"], cwd=checkout, check=True, capture_output=True)
assert MT.refusal(git(origin, "rev-parse", "pr"), repo=checkout, base="origin/main") == ""
# a PR that changes no tools file: nothing runs
git(origin, "checkout", "-q", "main"); git(origin, "checkout", "-qb", "docs"); write(origin, "docs/a.md", "x\n"); git(origin, "add", "-A"); git(origin, "commit", "-qm", "docs")
subprocess.run(["git", "fetch", "-q", "origin", "docs"], cwd=checkout, check=True, capture_output=True)
assert MT.refusal(git(origin, "rev-parse", "docs"), repo=checkout, base="origin/main") == ""

# ---- merge.py runs it before the merge in the Actions path (and only there) ----
import merge as MG
src = (Path(__file__).parent / "merge.py").read_text(encoding="utf-8"); assert "merged_tests" in src
import json
PR = {"number": 7, "state": "OPEN", "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": "a" * 40, "commits": [], "comments": [], "files": [], "statusCheckRollup": []}
MG.MR.review_refusal = lambda p, d: ""                          # the review rules are tested in test_merge_actions.py
MG.merge_where = lambda: "actions"
def gh(*a):
    if a[:2] == ("pr", "view"): return 0, json.dumps(PR)
    if a[:2] == ("pr", "diff"): return 0, "diff --git a/tools/x.py b/tools/x.py\n"
    if a[:2] == ("pr", "merge"): gh.merged.append(a); return 0, ""
    return 0, ""
gh.merged = []
rc, line = MG.merge_in_actions("7", gh, tests=lambda pr, sha: "tools tests fail on the PR merged with main: tools/test_new.py")
assert rc == 1 and line.startswith("REFUSED") and "tools/test_new.py" in line and gh.merged == [], (rc, line, gh.merged)
MG.R.merge_block = lambda pr, sha=None: ""
rc, line = MG.merge_in_actions("7", gh, tests=lambda pr, sha: ""); assert rc == 0 and gh.merged and "merged" in line, (rc, line)
print("ok #1827 tools tests run on the PR merged with main")
