"""#3809: merge.py refuses a PR whose files main changed AFTER the PR's CI started (CI never saw both changes together); a PR with no shared file merges as before.
Fake gh, fake gates. Run: python3 tools/runner/test_merge_stale_ci.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
import trust
_login = trust.login
trust.login = lambda c: _login(c) or ("igalgerman" if isinstance(c, dict) else "")
sys.argv.append("--dry-run")
import runner as R, merge as MG, merge_rules as MR
import fakegh
fakegh.install()

H = "a" * 40
TOOLDIFF = "diff --git a/tools/x.py b/tools/x.py\n+x = 1\n"
def iso(h, m=0): return f"2030-01-01T{h:02d}:{m:02d}:00Z"
CI_START = iso(12)                                         # the PR's checks started at 12:00 and finished at 12:20
def pj(files=("tools/x.py",), armed=False, started=CI_START, checks=None):
    cs = [{"name": "tests", "workflowName": "tests", "conclusion": "SUCCESS", "status": "COMPLETED", "startedAt": started, "completedAt": iso(12, 20)},
          {"name": "merge", "workflowName": "merge", "conclusion": "", "status": "IN_PROGRESS", "startedAt": iso(13)}]      # the merge job itself never counts
    return {"number": 7, "state": "OPEN", "isDraft": False, "labels": [], "headRefOid": H, "headRefName": "lane/5", "body": "Fixes #5", "mergeable": "MERGEABLE",
            "commits": [{"committedDate": iso(1)}], "files": [{"path": f} for f in files], "statusCheckRollup": checks if checks is not None else cs,
            "comments": [{"body": "ok\nTEST: T0\nVERDICT: PASS", "createdAt": iso(10), "author": {"login": "igalgerman"}}],
            "autoMergeRequest": {"enabledAt": iso(2)} if armed else None}

calls, PR, MAIN = [], {}, {}                              # MAIN: {commit sha: [files]} of the commits on main made after the CI started (listing as GitHub answers `since=`)
LIST_OK = [True]
def fake_gh(*a, **k):
    calls.append(a)
    if a[:2] == ("pr", "view"): return 0, json.dumps(PR)
    if a[:2] == ("pr", "diff"): return 0, TOOLDIFF
    if a[:2] == ("pr", "merge"): return 0, ""
    if a[:2] == ("pr", "list"): return 0, json.dumps([{"number": 7, "isDraft": False}])
    if a[:1] == ("api",) and "/commits?" in a[1]:
        assert "since=" + CI_START in a[1], a                    # asked from the start of the PR's CI
        return (0, json.dumps(list(MAIN))) if LIST_OK[0] else (1, "HTTP 502")
    if a[:1] == ("api",) and "/commits/" in a[1]: return 0, json.dumps(MAIN[a[1].rsplit("/", 1)[1]])
    return 0, ""
R.gh = fake_gh
R.ISSUE_LABELS = lambda n, log=None: []
R.GATE = lambda n: "none"
R.MERGE_OK = lambda *a: "closed"; R.APPROVER_OK = lambda *a, **k: False; R.REVIEW_OK = lambda *a, **k: True; R.AUTO_OK = lambda *a, **k: False
MG.merge_where = lambda: "actions"
merges = lambda: [a for a in calls if a[:2] == ("pr", "merge") and "--disable-auto" not in a]
disarms = lambda: [a for a in calls if "--disable-auto" in a]
def tests_ok(n, sha): return ""

# 0. the pure part: when did the CI start (the merge workflow's own run never counts; a rerun counts as its newest run)
assert MR.ci_started(pj()["statusCheckRollup"]) == CI_START
assert MR.ci_started([{"name": "t", "workflowName": "tests", "startedAt": iso(9)}, {"name": "t", "workflowName": "tests", "startedAt": iso(11)}]) == iso(11), "newest run of a check"
assert MR.ci_started([{"name": "a", "workflowName": "w", "startedAt": iso(9)}, {"name": "b", "workflowName": "w", "startedAt": iso(11)}]) == iso(9), "earliest start of the checks"
assert MR.ci_started([]) == "" and MR.ci_started([{"name": "merge", "workflowName": "merge", "startedAt": iso(5)}]) == ""

# 1. main changed a file of the PR after its CI started: refused, nothing merged
PR.clear(); PR.update(pj(files=("tools/x.py", "tools/y.py"))); MAIN.clear(); MAIN.update({"c" * 40: ["tools/y.py", "docs/z.md"]}); calls.clear()
rc, line = MG.merge_in_actions("7", tests=tests_ok)
assert rc == 1 and "tools/y.py" in line and "CI" in line and "docs/z.md" not in line and not merges(), (rc, line)
# 2. a PR with no shared file merges as before
calls.clear(); MAIN.clear(); MAIN.update({"c" * 40: ["docs/z.md"], "d" * 40: ["tools/other.py"]})
rc, line = MG.merge_in_actions("7", tests=tests_ok); assert rc == 0 and len(merges()) == 1, (rc, line)
calls.clear(); MAIN.clear()                                   # nothing changed on main since its CI
rc, line = MG.merge_in_actions("7", tests=tests_ok); assert rc == 0 and len(merges()) == 1, (rc, line)
# 3. the built copies are generated from the sources: two game PRs both rebuilding them are no shared change
PR.clear(); PR.update(pj(files=("oren2/talents.js", "oren2/index.html", "oren2/cf/public/index.html"))); MAIN.clear(); MAIN.update({"c" * 40: ["oren2/index.html", "oren2/cf/public/index.html", "oren2/arcade.js"]}); calls.clear()
rc, line = MG.merge_in_actions("7", tests=tests_ok); assert rc == 0 and len(merges()) == 1, (rc, line)
MAIN["c" * 40].append("oren2/talents.js"); calls.clear(); rc, line = MG.merge_in_actions("7", tests=tests_ok); assert rc == 1 and "oren2/talents.js" in line and "index.html" not in line and not merges(), line
# 4. an armed PR is taken off auto-merge (GitHub would merge it on the old CI); the same rule the 15-minute sweep applies
PR.clear(); PR.update(pj(files=("tools/y.py",), armed=True)); MAIN.clear(); MAIN.update({"c" * 40: ["tools/y.py"]}); calls.clear()
rc, line = MG.merge_in_actions("7", tests=tests_ok); assert rc == 1 and len(disarms()) == 1 and "disarmed" in line, (rc, line)
calls.clear(); rc, lines = MG.sweep_armed(); assert rc == 0 and len(disarms()) == 1 and any("tools/y.py" in l for l in lines), (rc, lines, calls)
PR["autoMergeRequest"] = None; calls.clear(); MAIN.clear(); rc, lines = MG.sweep_armed(); assert not lines and not disarms(), "an armed PR with no shared file is left alone"
# 5. the hand path (merge.py <pr>) and the runner's merge_pr use the same rule
PR.clear(); PR.update(pj(files=("tools/y.py",))); MAIN.clear(); MAIN.update({"c" * 40: ["tools/y.py"]}); calls.clear()
rc, line = MG.merge_pr("7", block=None); assert rc == 1 and "REFUSED" in line and "tools/y.py" in line and not merges(), (rc, line)
# 6. unreadable (the listing fails, no checks, no start time): nothing is refused for it (GitHub's own gate and the other rules stay)
LIST_OK[0] = False; calls.clear(); rc, line = MG.merge_in_actions("7", tests=tests_ok); LIST_OK[0] = True; assert rc == 0 and len(merges()) == 1, (rc, line)
PR.clear(); PR.update(pj(files=("tools/y.py",), checks=[{"name": "tests", "workflowName": "tests", "conclusion": "SUCCESS", "status": "COMPLETED"}])); calls.clear()
rc, line = MG.merge_in_actions("7", tests=tests_ok); assert rc == 0 and len(merges()) == 1 and not [a for a in calls if a[:1] == ("api",)], "no start time: no main listing at all"
# 7. a new head (main merged in, CI ran again) starts a later CI: the old main change is no longer 'after'
PR.clear(); PR.update(pj(files=("tools/y.py",), started=iso(15))); MAIN.clear(); calls.clear()
def later(*a, **k):
    if a[:1] == ("api",) and "/commits?" in a[1]: calls.append(a); assert "since=" + iso(15) in a[1]; return 0, "[]"
    return fake_gh(*a, **k)
R.gh = later; rc, line = MG.merge_in_actions("7", tests=tests_ok); R.gh = fake_gh
assert rc == 0 and len(merges()) == 1, (rc, line)
print("OK test_merge_stale_ci #3809")
