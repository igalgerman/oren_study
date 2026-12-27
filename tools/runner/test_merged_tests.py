"""#1827 (3): the merge step runs the tools tests on the PR MERGED with main, not on the PR alone. Real temporary git repo: a PR that is green alone and red
merged. Run: python3 tools/runner/test_merged_tests.py"""
import os, subprocess, sys, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import merged_tests as MT

# ---- pure: which tests run ----
files = lambda *a: list(a)
exists = lambda p: p in {"tools/runner/test_foo.py", "tools/runner/test_bar.py", "tools/test_x.py", "tools/runner/foo.py", "tools/split/test_common.py"}
sel = MT.select(files("tools/runner/foo.py"), files("tools/runner/bar.py"), exists)
assert sel == ["tools/runner/test_bar.py", "tools/runner/test_foo.py"], sel                       # a changed module -> its test, from either side, sorted
assert MT.select(files("tools/test_x.py", "README.md"), [], exists) == ["tools/test_x.py"]       # a changed test file runs itself
assert MT.select(files("oren2/talents.js", "docs/a.md"), [], exists) == []                       # no tools file: nothing to run (game tests run in the game CI)
assert MT.select(files("tools/runner/test_gone.py"), [], exists) == []                           # a deleted test is not run
assert MT.select(files("tools/runner/test_foo.py", "tools/runner/foo.py"), [], exists) == ["tools/runner/test_foo.py"]   # no double
assert MT.select(files("tools/split/common.py"), [], exists) == ["tools/split/test_common.py"]            # tools/split tests run in the tools CI too (review of PR 2159)
scn = files("tools/runner/scenarios_5523/a.py", "tools/runner/scenarios_5523/b.py")                    # #3557: a scenario file, from either side, runs the scenario suite once
suite = "tools/runner/test_5523_scenarios.py"
assert MT.select(scn, [], lambda p: p == suite) == MT.select([], scn, lambda p: p == suite) == [suite] and MT.select(scn, [], exists) == []
assert (Path(__file__).resolve().parents[2] / MT.SCENARIO_TEST).is_file(), "the scenario suite moved: fix SCENARIO_TEST"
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
import time
assert MT.refusal(pr_sha, repo=checkout, base="origin/main", deadline=time.time() - 1, log=lambda m: None) == ""       # no time left = a notice, not a refusal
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

# ---- security (review of PR 2159): the PR's test processes never see the job's token or file-command paths ----
os.environ.update(GH_TOKEN="tok-secret", MERGED_TESTS_TOKEN="tok-secret", GITHUB_OUTPUT="/x/out", GITHUB_ENV="/x/env", MERGE_APP_KEY="key-secret")
env = MT.test_env("/tmp/t")
assert not any(("tok-secret" in v or "key-secret" in v) for v in env.values()) and not any(k.startswith(("GITHUB", "GH_", "MERGE")) for k in env), env
assert "PATH" in env and env["OREN_TEST"] == "1"
cmd = MT._fetch_cmd("a" * 40); assert "tok-secret" not in " ".join(cmd) and any(x.startswith("http.https://github.com/.extraheader=") for x in cmd), "the token goes in one -c header of the fetch call"
assert MT._fetch_cmd("a" * 40, env={}) == ["fetch", "--no-tags", "-q", "origin", "a" * 40], "no token: a plain fetch"
# a PR test that prints its environment shows no secret (the run really uses test_env)
git(origin, "checkout", "-q", "main"); git(origin, "checkout", "-qb", "envpr"); write(origin, "tools/test_envdump.py", "import os\nassert not [k for k in os.environ if k.startswith(('GITHUB', 'GH_', 'MERGE')) or 'secret' in os.environ[k]], sorted(os.environ)\n")
git(origin, "add", "-A"); git(origin, "commit", "-qm", "env test"); subprocess.run(["git", "fetch", "-q", "origin", "envpr"], cwd=checkout, check=True, capture_output=True)
assert MT.refusal(git(origin, "rev-parse", "envpr"), repo=checkout, base="origin/main") == "", "the PR's test saw a secret in its environment"
for k in ("GH_TOKEN", "MERGED_TESTS_TOKEN", "GITHUB_OUTPUT", "GITHUB_ENV", "MERGE_APP_KEY"): del os.environ[k]

# ---- merge.py: the merge job only READS the result of the token-free job; merged_results shares ONE deadline ----
import merge as MG, json
src = (Path(__file__).parent / "merge.py").read_text(encoding="utf-8")
assert "merged_tests.refusal(sha)" not in src and "MERGED_TESTS" in src, "the merge job (App token) never runs PR code"
# fair_deadline: the remaining time / the PRs left, never past the shared deadline
assert MG.fair_deadline(100, 400, 3) == 200 and MG.fair_deadline(100, 400, 1) == 400 and MG.fair_deadline(500, 400, 2) == 400
assert MG.fair_deadline(100, 400, 0) == 400
PRS = {"7": "a" * 40, "8": "b" * 40, "9": "c" * 40}
def gh(*a):
    if a[:2] == ("pr", "view"): return 0, json.dumps({"state": "OPEN", "isDraft": a[2] == "9", "headRefOid": PRS[a[2]], "author": {"login": "igalgerman"}, "isCrossRepository": False})
    return 1, ""
clock = [1000.0]; seen = []
def slow_red(sha, dl):                                   # each red PR burns everything its share allows
    seen.append((sha[0], dl - clock[0])); clock[0] = dl; return "tools tests fail on the PR merged with main: tools/test_n.py"
MG._main_sha = lambda: ""                       # #3061: these cases check the failures only; the recorded main is tested in test_merge_actions.py
res = MG.merged_results(["7", "8", "9"], gh=gh, test=slow_red, deadline=1300.0, now=lambda: clock[0])
assert set(res) == {"7", "8"} and res["7"]["sha"] == "a" * 40 and "test_n.py" in res["7"]["why"], res        # 9 is a draft: skipped
assert seen == [("a", 100.0), ("b", 100.0)], seen          # 300 s left / 3 PRs (the draft is skipped, but still counted as a PR left), then 200 / 2
# two ready PRs: the second one still gets its share, so the whole call ends by the deadline (the job limit)
clock[0] = 1000.0; seen.clear()
res = MG.merged_results(["7", "8"], gh=gh, test=slow_red, deadline=1300.0, now=lambda: clock[0]); assert clock[0] <= 1300.0 and [x[0] for x in seen] == ["a", "b"] and seen[0][1] == 150.0, (clock, seen)
# out of time: the rest is skipped with a notice, not refused
clock[0] = 1300.0; res = MG.merged_results(["7", "8"], gh=gh, test=lambda s, d: 1 / 0, deadline=1300.0, now=lambda: clock[0]); assert res == {}
# a passing PR is not in the result; closed PRs are skipped
assert MG.merged_results(["7"], gh=gh, test=lambda s, d: "", deadline=2000.0, now=lambda: 1000.0) == {}
assert MG.merged_results(["7"], gh=lambda *a: (0, json.dumps({"state": "CLOSED", "headRefOid": "a" * 40})), test=lambda s, d: 1 / 0, deadline=2000.0, now=lambda: 1000.0) == {}
# review of PR 2159: a stranger's PR or a fork is never fetched or run (the tests are the PR's own code, run in the repo's context)
PRS["10"] = "d" * 40; PRS["11"] = "e" * 40; PRS["12"] = "f" * 40
who = {"10": ({"login": "stranger"}, False), "11": ({"login": "igalgerman"}, True), "12": ({}, False), "7": ({"login": "app/oren-study-bot"}, False)}
def gh_who(*a):
    if a[:2] == ("pr", "view"): return 0, json.dumps({"state": "OPEN", "isDraft": False, "headRefOid": PRS[a[2]], "author": who[a[2]][0], "isCrossRepository": who[a[2]][1]})
    return 1, ""
ran = []
res = MG.merged_results(["10", "11", "12", "7"], gh=gh_who, test=lambda sha, dl: ran.append(sha[0]) or "tools tests fail on the PR merged with main: tools/test_n.py", deadline=5000.0, now=lambda: 1000.0)
assert ran == ["a"] and set(res) == {"7"}, (ran, res)      # only the App bot's PR 7 ran: a stranger, a fork and a PR with no author never did (no test(), so never fetched)
# the CLI: --merged-tests lists the PRs and prints one `result=<json>` line (pc mode: nothing)
MG.merge_where = lambda: "actions"; MG.open_prs = lambda gh=None: ["7"]; MG._R().gh = gh
import merged_tests as _mt; _mt.refusal = lambda sha, deadline=None, **k: "tools tests fail on the PR merged with main: tools/test_n.py"
import io, contextlib
buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = MG.main(["--merged-tests", "--all"])
line = [l for l in buf.getvalue().splitlines() if l.startswith("result=")][0]; assert rc == 0 and json.loads(line[7:])["7"]["sha"] == "a" * 40, buf.getvalue()
assert MG.targets(["--pr", "7", "--pr", "#8", "--pr", "7"], gh=gh) == ["7", "8"] and MG.targets(["--bogus"]) is None
MG.merge_where = lambda: "pc"; buf = io.StringIO()
with contextlib.redirect_stdout(buf): MG.main(["--merged-tests", "--all"])
assert "result={}" in buf.getvalue()
# merge_in_actions reads MERGED_TESTS from env: a failing head is REFUSED, another head (the PR moved) or no entry is not
MG.merge_where = lambda: "actions"
PR = {"number": 7, "state": "OPEN", "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": "a" * 40, "commits": [], "comments": [], "files": [], "statusCheckRollup": []}
MG.MR.review_refusal = lambda p, d: ""                          # the review rules are tested in test_merge_actions.py
def gh2(*a):
    if a[:2] == ("pr", "view"): return 0, json.dumps(PR)
    if a[:2] == ("pr", "diff"): return 0, "diff --git a/tools/x.py b/tools/x.py\n"
    if a[:2] == ("pr", "merge"): gh2.merged.append(a); return 0, ""
    return 0, ""
gh2.merged = []; MG._R().merge_block = lambda pr, sha=None: ""
os.environ["MERGED_TESTS"] = json.dumps({"7": {"sha": "a" * 40, "why": "tools tests fail on the PR merged with main: tools/test_new.py"}})
rc, line = MG.merge_in_actions("7", gh2); assert rc == 1 and line.startswith("REFUSED") and "tools/test_new.py" in line and gh2.merged == [], (rc, line)
os.environ["MERGED_TESTS"] = json.dumps({"7": {"sha": "f" * 40, "why": "old head failed"}}); rc, line = MG.merge_in_actions("7", gh2); assert rc == 0 and gh2.merged, (rc, line)
gh2.merged.clear(); os.environ["MERGED_TESTS"] = "not json"; rc, line = MG.merge_in_actions("7", gh2); assert rc == 0 and gh2.merged, "unreadable result refuses nothing"
del os.environ["MERGED_TESTS"]
print("ok #1827 tools tests run on the PR merged with main")
