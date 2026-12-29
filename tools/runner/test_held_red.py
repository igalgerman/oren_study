"""#3492: a PR held for the owner's / approver's merge-OK whose checks turn red gets a fix run (the hold is released), and `journal_events.py prs`
lists it as red with who acts. Run: python3 tools/runner/test_held_red.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
sys.argv.append("--dry-run")
import runner as R, merge_rules as MR, mergegap as MG, trust
R.HIS_REASON = lambda pr, log=None: ""      # #6493: tested in test_6493_owner_gate.py
_login = trust.login
trust.login = lambda c: _login(c) or ("igalgerman" if isinstance(c, dict) else "")

H1 = "a" * 40
RED = [{"name": "tools", "conclusion": "FAILURE", "status": "COMPLETED", "startedAt": "2030-01-01T00:00:00Z"}]
GREEN = [{"name": "tools", "conclusion": "SUCCESS", "status": "COMPLETED", "startedAt": "2030-01-01T00:00:00Z"}]

# (1) the rule: the newest run per check decides; pending is not red; a nameless STARTUP_FAILURE cannot be fixed by a worker
assert MR.red_checks(RED) == ["tools"]
assert MR.red_checks(GREEN) == []
assert MR.red_checks([{"name": "tools", "status": "IN_PROGRESS"}]) == []
assert MR.red_checks(RED + [{"name": "tools", "conclusion": "SUCCESS", "startedAt": "2030-01-02T00:00:00Z"}]) == [], "a newer green run of the same check wins"
assert MR.red_checks([{"state": "FAILURE", "name": "tests-tree"}]) == ["tests-tree"], "a commit status carries only `state`"
assert MR.red_checks([{"conclusion": "STARTUP_FAILURE"}]) == []
assert MR.red_checks([{"name": "merge", "workflowName": "merge", "conclusion": "FAILURE"}]) == [], "the merge workflow's own run never counts"

# (2) pr_resume_info carries the red check names of the head (none when the rollup was not asked for)
base = {"number": 7, "mergeable": "MERGEABLE", "headRefOid": H1, "commits": [{"committedDate": "2029-12-31T00:00:00Z"}], "comments": []}
assert R.pr_resume_info({**base, "statusCheckRollup": RED})["ci_red"] == ["tools"]
assert R.pr_resume_info({**base, "statusCheckRollup": GREEN})["ci_red"] == []
assert R.pr_resume_info(base)["ci_red"] == []

# (3) a head held for the merge-OK stays held while its checks are not red, and is released as soon as they turn red (the same head)
class E: unreadable = False; pr = 7; sha = H1; issues = [5]; model = False; kind = ""
R.CFG["merge_ok_hold"] = True
R.MERGE_OK = lambda pr, sha, issues: "closed"
R.MERGE_OK_POST = lambda *a, **k: None
assert R.merge_ok_hold(5, E) is True
assert R.held_merge_ok(5, {"pr": 7, "sha": H1, "ci_red": []}) is True and R._resume_file(5, "merge_ok_hold").exists()
assert R.held_merge_ok(5, {"pr": 7, "sha": H1, "ci_red": ["tools"]}) is False and not R._resume_file(5, "merge_ok_hold").exists(), "red checks release the hold"
# an Opus-approver wait (model hold) is released by red checks too
class EM(E): model = True
assert R.merge_ok_hold(5, EM) is True
assert R.held_merge_ok(5, {"pr": 7, "sha": H1, "ci_red": ["tools"]}) is False and not R._resume_file(5, "merge_ok_hold").exists()

# (4) open_pr_resumes starts the held issue with a red head (it was skipped before); a green held one is still not started
R.merge_ok_hold(5, E)
chosen = [{"number": 5}]
green_info = {"pr": 7, "sha": H1, "mergeable": "MERGEABLE", "verdict": "VERDICT: PASS", "review": "", "test": "", "ci_red": []}
assert R.open_pr_resumes(chosen, lambda n: green_info) == [], "held and green: nothing starts"
R.merge_ok_hold(5, E)
red_info = {**green_info, "ci_red": ["tools"]}
assert R.open_pr_resumes(chosen, lambda n: red_info) == chosen, "held and red: the issue starts"
assert not R._resume_file(5, "merge_ok_hold").exists(), "the hold is gone"
assert R.pr_waits(5, lambda n: red_info) is False

# (5) the orphan pass (in-progress, no live run) does not skip a held issue whose head is red
R.merge_ok_hold(5, E)
resumed = []
issues = [{"number": 5, "labels": ["in-progress"], "title": "t", "createdAt": ""}]
def orphans(info):
    seen = {"5": 0.0}
    return R.orphan_resumes(issues, set(), lambda n: info, resumed.append, lambda m: None, seen, 10_000, locked=lambda n: False, where=lambda n: "remote", grace=0)
assert orphans(green_info) == [], "held and green: left alone"
assert [n for n, _ in orphans(red_info)] == [5], "held and red: picked up"

# (6) the merge step: a held PR (MergeOkWaiting) with red checks returns rc 6 (CI RED) instead of waiting: the resolve / fix round of the runner runs
def waiting(*a, **k): raise R.MergeOkWaiting("PR #7 waits for the owner's merge-OK (head aaaaaaa)", pr=7, sha=H1, issues=[5])
checks = [RED]
R.gh = lambda *a, **k: (0, json.dumps({"statusCheckRollup": checks[0], "mergeable": "MERGEABLE"}))
assert R.held_red(7) == ["tools"]
checks[0] = GREEN
assert R.held_red(7) == []
R.gh = lambda *a, **k: (1, "boom")
assert R.held_red(7) == [], "unreadable: no news, stays held"
checks[0] = RED
R.gh = lambda *a, **k: (0, json.dumps({"statusCheckRollup": checks[0]}))
REAL_WAIT = R.merge_ok_wait
R.merge_ok_wait = waiting
R.carry_main_moves = lambda pr, br, wt, sha, log=None: sha
R.remote.pr_where = lambda n, run=None: (7, "lane/5", R.REPO if hasattr(R, "REPO") else "")
rc, out = R.ci_integrate(5, None, None, None, H1)
assert rc == 6 and out.splitlines()[0] == "CI RED" and "tools" in out, (rc, out)
checks[0] = GREEN
try: R.ci_integrate(5, None, None, None, H1); raise SystemExit("a green held PR must still wait")
except R.MergeOkWaiting: pass

# (6b) the REAL merge-OK wait with an owner-merge label and a closed gate: its `update` (mech_update) merges main in and pushes a NEW head whose checks
# are pending, so a red held PR was held again with no fix run (the incident). The red head is read BEFORE the update can move it.
R.merge_ok_wait = REAL_WAIT
R.effective_labels = lambda d, il, log=None: (d.get("labels"), "")
R.with_patches = lambda pr, d, log=None: d
R.AUTO_OK = lambda *a, **k: False; R.APPROVER_OK = lambda *a, **k: False; R.APPROVER_ASK = lambda *a, **k: False
R.APPROVER_FIRST = lambda *a, **k: ""; R._approver_code = lambda *a, **k: None
R.time.sleep = lambda s: None
updates = []
R.mech_update = lambda pr, br, log=None: updates.append(pr) or (0, "", "b" * 40)       # would push a new head
view = {"labels": [{"name": "owner-merge"}], "body": "Fixes #5", "title": "t", "files": []}
checks[0] = RED
R.gh = lambda *a, **k: (0, json.dumps({**view, "statusCheckRollup": checks[0]}))
rc, out = R.ci_integrate(5, None, None, None, H1)
assert rc == 6 and out.startswith("CI RED") and updates == [], (rc, out, updates)            # red: no update, no new head, the fix round
checks[0] = GREEN
try: R.ci_integrate(5, None, None, None, H1); raise SystemExit("a green held PR must still wait")
except R.MergeOkWaiting: pass
assert updates == [7], updates                                                                # green: the update (#1252) still runs once, as before

# (7) journal_events.py prs (mergegap.snapshot): a red PR is listed with who acts, with or without a PASS for its head, held or not
NOW = 1_800_000_000.0
def iso(t):
    import time; return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def pr(num, verdict=True, rollup=RED, labels=(), draft=False):
    cs = [{"body": "ok\nTEST: T0\nVERDICT: PASS", "createdAt": iso(NOW - 3000), "author": {"login": "igalgerman"}}] if verdict else []
    return {"number": num, "headRefName": f"lane/{num}", "headRefOid": H1, "isDraft": draft, "mergeable": "MERGEABLE", "autoMergeRequest": None,
            "labels": [{"name": l} for l in labels], "statusCheckRollup": rollup, "commits": [{"committedDate": iso(NOW - 6000)}],
            "comments": cs, "files": [{"path": "tools/x.py"}], "body": f"Fixes #{num}", "updatedAt": iso(NOW - 3000), "title": f"t{num}"}
rows = {r["pr"]: r for r in MG.snapshot([pr(1), pr(2, verdict=False), pr(3, labels=["owner-merge"]), pr(4, verdict=False, labels=["owner-merge"]), pr(5, rollup=GREEN, verdict=False)])}
for k in (1, 2, 3, 4):
    assert rows[k]["reason"].startswith("red check: tools") and "fix run" in rows[k]["who"], rows[k]
assert 5 not in rows, "green with no PASS is not listed"
assert MG.snapshot([pr(6, draft=True, verdict=False)]) == [], "a draft is the worker's, not red here"
print("ok #3492 held PR with red checks")
