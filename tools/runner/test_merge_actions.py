"""#862 merge in GitHub Actions: the one rule module (merge_rules.py) + merge.py --pr/--issue + merge_where. Fake gh, fake gates.
Run: python3 tools/runner/test_merge_actions.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
import trust
_login = trust.login
trust.login = lambda c: _login(c) or ("igalgerman" if isinstance(c, dict) else "")      # fixtures without an author: the owner
sys.argv.append("--dry-run")
import tester
import runner as R, merge as MG, merge_rules as MR, mergegap
import time; time.sleep = lambda s: None   # #5547: no real retry waits (owner_q.gate_read waited 5 + 15 s per unreadable card; importing owner_q here changes what it binds)
import fakegh
fakegh.install()          # #1161: merge_block reads through run(); a fake gh on PATH, never the real one

H = "a" * 40
T0DIFF = "diff --git a/oren2/x.js b/oren2/x.js\n+++ b/oren2/x.js\n+let a = 1\n"
T3DIFF = "diff --git a/oren2/x.js b/oren2/x.js\n+++ b/oren2/x.js\n+function say(t) { return t }\n"
TOOLDIFF = "diff --git a/tools/x.py b/tools/x.py\n+x = 1\n"
def iso(h): return f"2030-01-01T{h:02d}:00:00Z"

def rr(p, diff=T0DIFF): return MR.review_refusal(p, diff)
def pj(verdict="VERDICT: PASS", test=None, level="T0", checks=None, labels=(), draft=False, files=("tools/x.py",), head=H, body="Fixes #5", extra=()):
    cs = []
    if verdict: cs.append({"body": f"ok\nTEST: {level}\n{verdict}", "createdAt": iso(10), "author": {"login": "igalgerman"}})
    if test: cs.append({"body": test, "createdAt": iso(11), "author": {"login": "igalgerman"}})
    cs += list(extra)
    return {"number": 7, "isDraft": draft, "labels": [{"name": l} for l in labels], "headRefOid": head, "headRefName": "lane/5", "body": body,
            "mergeable": "MERGEABLE", "commits": [{"committedDate": iso(1)}], "comments": cs, "files": [{"path": f} for f in files],
            "statusCheckRollup": checks if checks is not None else [{"name": "tests", "workflowName": "tests", "conclusion": "SUCCESS", "status": "COMPLETED"}]}

# ---- review_refusal (pure): verdict for the head, TEST: PASS for T1+, tests green ----
assert rr(pj()) == ""
assert rr(pj(verdict="VERDICT: PASS-NOTES polish")) == ""                  # blue merges too
assert "review" in rr(pj(verdict=None))                                    # no VERDICT
assert "review" in rr(pj(verdict="VERDICT: FIX x")) and "review" in rr(pj(verdict="VERDICT: RED x"))
old = pj(); old["commits"] = [{"committedDate": iso(20)}]                                  # review is older than the head commit
assert "review" in rr(old)
untrusted = pj(verdict=None, extra=[{"body": "VERDICT: PASS", "createdAt": iso(10), "author": {"login": "stranger"}}])
trust.login = lambda c: (c.get("author") or {}).get("login", "") if isinstance(c, dict) else ""
assert "review" in rr(untrusted), "an untrusted author's VERDICT never counts (#800)"
trust.login = lambda c: _login(c) or ("igalgerman" if isinstance(c, dict) else "")
assert "tester" in rr(pj(level="T2", files=("oren2/talents.js",)))          # T2+ without TEST: PASS
assert rr(pj(level="T2", files=("oren2/talents.js",), test="TEST: PASS")) == ""
assert "tester" in rr(pj(level="T2", files=("oren2/talents.js",), test="TEST: FAIL repro"))
assert rr(pj(level="T2", files=("tools/x.py",)), TOOLDIFF) == ""                      # no game file = T0 (as the runner does, #1478)
assert "draft" in rr(pj(draft=True))
red = [{"name": "tests", "workflowName": "tests", "conclusion": "FAILURE", "status": "COMPLETED"}]
pend = [{"name": "tests", "workflowName": "tests", "conclusion": "", "status": "IN_PROGRESS"}]
assert "tests" in rr(pj(checks=red)) and "tests" in rr(pj(checks=pend)) and "tests" in rr(pj(checks=[]))
mine = {"name": "merge", "workflowName": "merge", "conclusion": "", "status": "IN_PROGRESS"}   # the merge job itself is running: it never counts
assert rr(pj(checks=[pj()["statusCheckRollup"][0], mine])) == ""
assert "tests" in rr(pj(checks=[mine]))                                      # only itself = no tests yet
import tester as _T5691                                                                    # #5691: with no diff the level uses the runner's own path list
for _f in _T5691.GAME_PATHS: assert MR.level_of({"files": [{"path": _f + "a.js"}]}, "TEST: T2") == "T2", _f
assert MR.level_of({"files": [{"path": "tools/x.py"}]}, "TEST: T2") == "T0"
assert "never merges itself" not in MR.level_of.__doc__
assert MR.green is mergegap.green and MR.level_of is mergegap.level_of, "mergegap uses the same rule functions (no copy)"
assert MR.where({}) == "pc" and MR.where({"merge_where": "actions"}) == "actions" and MR.where({"merge_where": "x"}) == "pc"

# #746 (review of PR #1696): the level is the runner's tester.gate level = reviewer level raised to T3 by sync/speech code in the DIFF, lowered to T0 with no oren2/ file
g3 = pj(level="T0", files=("oren2/x.js",))
assert "tester" in rr(g3, T3DIFF) and "T3" in rr(g3, T3DIFF), "a T0 review of a PR that defines say() still needs the T3 tester"
assert rr(pj(level="T0", files=("oren2/x.js",), test="TEST: PASS"), T3DIFF) == ""
assert rr(g3, T0DIFF) == "" and rr(pj(level="T2", files=("oren2/x.js",)), TOOLDIFF) == "", "T0 stays T0; no game file in the diff = T0"
assert "diff" in MR.review_refusal(g3, ""), "an unreadable diff is refused"
assert tester.effective_level("TEST: T0", T3DIFF) == "T3" and tester.effective_level("TEST: T2", TOOLDIFF) == "T0" and tester.effective_level("TEST: T1", "") == "T1"

# ---- merge.py --pr: every block -> no merge; all green -> merge with --match-head-commit ----
calls, PR, ISSUE_L, DIFF = [], {}, {}, [T0DIFF]
def fake_gh(*a, **k):
    calls.append(a)
    if a[:2] == ("pr", "view"): return 0, json.dumps(PR)
    if a[:2] == ("pr", "diff"): return (0, DIFF[0]) if DIFF[0] is not None else (1, "boom")
    if a[:2] == ("pr", "merge"): return 0, ""
    if a[:2] == ("pr", "list"): return 0, json.dumps([PR])
    if a[:2] == ("issue", "view"): return 0, json.dumps({"labels": [{"name": x} for x in ISSUE_L.get(int(a[2]), [])]})
    return 0, ""
R.gh = fake_gh
R.ISSUE_LABELS = lambda n, log=None: ISSUE_L.get(n, [])
R.GATE = lambda n: "none"
R.MERGE_OK = lambda pr, head, issues: "closed"
R.APPROVER_OK = lambda *a, **k: False
R.REVIEW_OK = lambda *a, **k: True          # #2644: the Opus-review log is tested in test_automerge_gate.py
R.AUTO_OK = lambda *a, **k: False          # #1910: the old Tier R tests below run with the no-card rule off; the new rule is tested at the end
MG.merge_where = lambda: "actions"
merges = lambda: [a for a in calls if a[:2] == ("pr", "merge")]
def go(p, diff=T0DIFF, argv=("--pr", "7")):
    PR.clear(); PR.update(p); DIFF[0] = diff; calls.clear(); return MG.main(list(argv))

assert go(pj()) == 0
m = merges(); assert len(m) == 1 and m[0][m[0].index("--match-head-commit") + 1] == H and "--squash" in m[0] and "--auto" not in m[0], m
for bad in (pj(labels=("blocked",)), pj(labels=("no-automerge",)), pj(labels=("owner-merge",)),     # labels (Tier R gate is closed)
            pj(draft=True), pj(verdict=None), pj(checks=red), pj(checks=pend),
            pj(level="T2", files=("oren2/talents.js",)), pj(files=(".github/workflows/merge.yml",))):  # Tier R path with no label
    assert go(bad) == 1 and not merges(), bad
assert go(pj(level="T0", files=("oren2/x.js",)), diff=T3DIFF) == 1 and not merges(), "T0 review + T3 diff + no TEST: PASS: the tester gate holds"
assert go(pj(), diff=None) == 1 and not merges(), "unreadable diff: no merge"
done = pj(); done["state"] = "MERGED"; assert go(done) == 0 and not merges(), "already merged (a second run): nothing to do, no error"
R.GATE = lambda n: "closed"; assert go(pj()) == 1 and not merges(), "owner gate closed"
R.GATE = lambda n: "error"; assert go(pj()) == 1 and not merges(), "owner gate unreadable"
R.GATE = lambda n: "open"; assert go(pj()) == 0 and len(merges()) == 1
ISSUE_L[5] = ["no-automerge"]; assert go(pj()) == 1 and not merges(), "the issue's Tier R label"; ISSUE_L.clear()
R.MERGE_OK = lambda pr, head, issues: "open"; assert go(pj(labels=("no-automerge",))) == 0 and len(merges()) == 1, "Tier R with the owner's merge-OK for this head"
R.MERGE_OK = lambda pr, head, issues: "closed"
# the guard reads the head it merges: a head that moved after the checks is not merged with the old sha
# a merge refused by GitHub: a head that moved / a conflict / already merged is a normal race (exit 1, not ready); anything else is exit 3
def refusing(text):
    def f(*a, **k):
        calls.append(a)
        if a[:2] == ("pr", "view"): return 0, json.dumps(PR)
        if a[:2] == ("pr", "diff"): return 0, T0DIFF
        if a[:2] == ("pr", "merge"): return 1, text
        return 0, ""
    return f
for text, want in (("Head branch was modified. Review and try the merge again.", 1), ("Pull request is not mergeable: the merge commit cannot be cleanly created", 1),
                   ("Pull request was already merged", 1), ("HTTP 500 boom", 3)):
    R.gh = refusing(text); assert go(pj()) == want, (text, want)
R.gh = fake_gh   # the merge itself failed: exit 3

# ---- merge_where = "pc" keeps today's runner merge: the workflow merges nothing ----
MG.merge_where = lambda: "pc"
assert go(pj()) == 0 and not merges() and not [a for a in calls if a[0] == "pr" and a[1] != "view"], "pc: nothing is merged, no gh write"
# unknown flags and missing numbers: exit 2, nothing runs
for argv in (["--pr"], ["--pr", "x"], ["--pr", "7", "--force"], ["--bogus"], [], ["7", "8"], ["--all", "7"]):
    calls.clear(); assert MG.main(argv) == 2 and not calls, argv
# the old way (orchestrator `merge.py N`, auto-merge armed) is unchanged whatever merge_where says
MG.merge_where = lambda: "actions"; PR.clear(); PR.update(pj()); calls.clear()
assert MG.main(["7"]) == 0 and "--auto" in merges()[0]

# ---- --issue N (an owner answer opens a gate): every open PR that names the issue is tried ----
MG.merge_where = lambda: "actions"; PR.clear(); PR.update(pj()); calls.clear()
assert MG.main(["--issue", "5"]) == 0 and len(merges()) == 1
calls.clear(); PR["body"] = "Fixes #9"; assert MG.main(["--issue", "5"]) == 0 and not merges(), "a PR of another issue is left alone"

# ---- --all (the schedule backstop): every open, non-draft PR is tried; pc mode: nothing ----
def two(*a, **k):
    if a[:2] == ("pr", "list"): calls.append(a); return 0, json.dumps([{"number": 7, "isDraft": False}, {"number": 8, "isDraft": True}, {"number": 9, "isDraft": False}])
    return fake_gh(*a, **k)
R.gh = two; MG.merge_where = lambda: "actions"; PR.clear(); PR.update(pj()); DIFF[0] = T0DIFF; calls.clear()
assert MG.main(["--all"]) == 0 and len(merges()) == 1, "#3061: 7 merges; 9 was tested against the main from before 7 and waits for the next pass (the draft 8 is not tried)"
calls.clear(); assert MG.main(["--pr", "7"]) == 0 and len(merges()) == 1, "a single PR is not held"
# #3061: two PRs green alone, red together: the second one's merged-tests result is from the old main -> held, head untouched
calls.clear(); out = MG.merge_batch(["7", "9"]); assert out[0] == 0 and len(merges()) == 1 and not [a for a in calls if a[:2] == ("pr", "update-branch")], "no head change"
assert "main moved" in out[1][1], out
# #3061 (review): separate runs (merge.yml starts merge.py once per --pr): the merged-tests result records the main it ran on; a moved main refuses the merge, head untouched
MG.merge_where = lambda: "actions"; PR.clear(); PR.update(pj()); DIFF[0] = T0DIFF; calls.clear()
rc_, line_ = MG.merge_in_actions("7", tests=lambda n, sha: "", tested_main="a" * 40, current_main=lambda: "b" * 40)
assert rc_ == 1 and "main moved" in line_ and not merges() and not [a for a in calls if a[:2] == ("pr", "update-branch")], (rc_, line_)
calls.clear(); rc_, line_ = MG.merge_in_actions("7", tests=lambda n, sha: "", tested_main="a" * 40, current_main=lambda: "a" * 40)
assert rc_ == 0 and len(merges()) == 1, "same main: merges"
calls.clear(); rc_, line_ = MG.merge_in_actions("7", tests=lambda n, sha: "", tested_main="a" * 40, current_main=lambda: "")
assert rc_ == 1 and not merges(), "main unreadable: refused"
assert MG.merged_results_env({"MERGED_TESTS": json.dumps({"_main": "c" * 40, "7": {"sha": H, "why": "x"}})})["_main"] == "c" * 40
assert MG.merged_results([], gh=lambda *a: (0, ""), main_sha=lambda: "d" * 40) == {}, "nothing tested: no record"
calls.clear(); gh_pr = lambda *a: (0, json.dumps({"state": "OPEN", "isDraft": False, "headRefOid": H, "author": {"login": "x"}, "isCrossRepository": False}))
import trust as _t; _ok = _t.ok; _t.ok = lambda p: True
assert MG.merged_results(["7"], gh=gh_pr, test=lambda sha, dl: "", main_sha=lambda: "d" * 40) == {"_main": "d" * 40}, "a green PR still records the main it ran on"
_t.ok = _ok
# a refused first PR does not move main: the second is still tried
tried = []; fake = lambda pr: (tried.append(pr) or ((1, f"REFUSED: PR #{pr}") if pr == "1" else (0, f"PR #{pr}: merged (squash)")))
rc_, ls_ = MG.merge_batch(["1", "2", "3"], fake)
assert rc_ == 1 and tried == ["1", "2"] and ls_[1] == "PR #2: merged (squash)" and "held" in ls_[2], (tried, ls_)
MG.merge_where = lambda: "pc"; calls.clear(); assert MG.main(["--all"]) == 0 and not merges(), "pc mode merges nothing (#2972: the sweep only disarms)"
R.gh = fake_gh; MG.merge_where = lambda: "actions"

# ---- runner side: merge_where = actions -> the runner arms nothing and waits for the workflow's merge; mergegap does nothing ----
assert R.merge_grace(False, 3600, 30) == 4 and R.merge_grace(True, 3600, 30) == 121
st = iter(["open", "open", "merged"])
assert R.ci_merge(lambda: [{"name": "tests", "bucket": "pass"}], None, lambda: False, lambda s: None, mark=lambda: "auto", state=lambda: next(st),
                  grace=R.merge_grace(True, 3600, 30)) == ("merged",), "the runner waits while the workflow merges"
assert mergegap.tick(fake_gh, lambda pr: 1 / 0, lambda *a: 1 / 0, os.path.join(os.environ["RUNNER_RUNS"], "mg.json"), where="actions") == []

# ---- the workflow file: right triggers, the App token, main's code only, the same script ----
from pathlib import Path
wf = (Path(__file__).resolve().parents[2] / ".github/workflows/merge.yml").read_text(encoding="utf-8")
assert "schedule:" in wf and "--all" in wf, "a backstop trigger: a check that finishes after `tests` (kidname, preview, game-only) or a gate that opens later re-runs the sweep"
for need in ("workflow_run:", "workflows: [tests]", "issue_comment:", "actions/create-github-app-token@5d869da34e18e7287c1daad50e0b8ea0f506ce69 # v1.11.0", "MERGE_APP_ID", "MERGE_APP_KEY",
             "tools/runner/merge.py", "default_branch", "merge_where", "OREN_NO_APP_MINT"):
    assert need in wf, need
assert "github.event.pull_request.head" not in wf and "pull_request_target" not in wf, "never runs the PR's own code"
assert "GH_TOKEN: ${{ steps.app.outputs.token }}" in wf and "secrets.GITHUB_TOKEN" not in wf, "the merge uses the App token, not GITHUB_TOKEN"
# #1827 (3) + review of PR 2159: the PR's own tests run in a SEPARATE job with no App token and no secrets; the merge job only reads the result
import re
jobs = re.split(r"(?m)^  (?=merged-tools:|merge:)", wf.split("\njobs:\n", 1)[1])
mt, mj = next(j for j in jobs if j.startswith("merged-tools:")), next(j for j in jobs if j.startswith("merge:"))
for forbidden in ("create-github-app-token", "MERGE_APP", "secrets.", "steps.app"): assert forbidden not in mt, f"the merged-tools job must not hold {forbidden}"
assert "persist-credentials: false" in mt and "contents: read" in mt and "pull-requests: read" in mt and "merge.py --merged-tests" in mt and "continue-on-error: true" in mt
assert "merged-tools" in mj.split("runs-on")[0] and "needs: merged-tools" in mj and "MERGED_TESTS: ${{ needs.merged-tools.outputs.result }}" in mj, "the merge job reads the result as data"
assert "--merged-tests" not in mj, "the token job never runs the PR tests"
assert "never runs PR code" in wf.split("\nname: merge")[0] and "merged-tools" in wf.split("\nname: merge")[0], "the header comment says where PR code runs"
import tomllib
cfg = tomllib.loads((Path(__file__).resolve().parent / "config.toml").read_text(encoding="utf-8"))
assert cfg.get("merge_where") == "pc", "the shipped default keeps today's runner merge"
print("test_merge_actions: ok")

# ---- #1910: PASS + green CI merges with no owner card; rule / secret PRs and failures do not ----
def F(*paths): return [{"path": x, "status": "modified"} for x in paths]
good = pj(labels=("owner-merge",))
assert MR.auto_merge_refusal(good, TOOLDIFF, F("tools/x.py")) == "", "PASS + green: no owner card"
assert MR.auto_merge_refusal(pj(verdict="VERDICT: PASS-NOTES p"), TOOLDIFF, F("tools/x.py")) == ""
for paths in (("CLAUDE.md",), ("FLOW.md",), (".claude/settings.json",), ("tools/runner/merge_rules.py".replace("merge_rules", "merge"),), ("tools/secrets_x.py",),
              ("tools/runner/merge_rules.py",), ("tools/runner/tester.py",)):
    assert MR.auto_merge_refusal(good, TOOLDIFF, F(*paths)), paths                       # still the owner's
assert MR.auto_merge_refusal(good, TOOLDIFF, F("tools/runner/merge_rules.py")) != "", "#1910 review: the no-card gate itself stays with the owner"
assert MR.auto_merge_refusal(pj(labels=("keep-owner",)), TOOLDIFF, F("tools/x.py")), "keep-owner stays with the owner"
assert MR.auto_merge_refusal(good, TOOLDIFF, None), "unreadable file list"
assert MR.auto_merge_refusal(pj(checks=red), TOOLDIFF, F("tools/x.py")), "red CI never merges"
assert MR.auto_merge_refusal(pj(verdict="VERDICT: FIX x"), TOOLDIFF, F("tools/x.py")), "failed review never merges"
# through the real guard: Tier R label, closed owner gate, AUTO_OK wired with a fake file list
_until = MR.STANDING_UNTIL; MR.STANDING_UNTIL = "9999-12-31"   # #2018 review: these runs use the real date; the expiry itself is tested below with an explicit `today`
R.AUTO_OK = R._auto_ok; R._approver_files = lambda pr, log=None: (F(*FILES[0]), {})
FILES = [("tools/x.py",)]
R.GATE = lambda n: "none"                                       # no owner question gates the issue (#2837: with one, only the head's merge-OK card merges a Tier R PR; test_owner_gap.py)
assert go(pj(labels=("owner-merge",))) == 0 and len(merges()) == 1, "owner-merge PR with PASS + green merges, no card"
R.GATE = lambda n: "open"; assert go(pj(labels=("owner-merge",))) == 1 and not merges(), "#2837: an owner question of the issue was answered: no card = no merge"
R.GATE = lambda n: "none"
assert go(pj(labels=("no-automerge",), checks=red)) == 1 and not merges(), "red CI"
FILES[0] = ("CLAUDE.md",); assert go(pj(labels=("owner-merge",))) == 1 and not merges(), "CLAUDE.md change needs the owner"
FILES[0] = ("tools/x.py",); assert go(pj(labels=("owner-merge",), verdict=None)) == 1 and not merges()
MR.STANDING_UNTIL = _until
# ---- #2018: the standing approval is a record with an expiry; Tier R paths still need a card; a conflict-only new head needs nothing new ----
assert MR.standing_refusal("2026-12-04") == "" and "expired" in MR.standing_refusal("2027-03-05")
assert MR.auto_merge_refusal(good, TOOLDIFF, F("tools/x.py"), today="2027-03-05"), "expired: the owner card is back"
assert MR.auto_merge_refusal(good, TOOLDIFF, F("tools/x.py"), today="2026-12-04") == "", "normal PR: no card"
assert MR.auto_merge_refusal(good, TOOLDIFF, F("tools/runner/merge_ok.py"), today="2026-12-04"), "Tier R / approval-rule PR: still a card"
assert MR.auto_merge_refusal(good, TOOLDIFF, F("tools/x.py"), today="2026-12-04") == MR.auto_merge_refusal(good, TOOLDIFF, F("tools/x.py"), today="2026-12-05"), "a new head with the same diff: same answer"
print("OK test_merge_actions #1910")
