"""#6838: a pull request with the `blocked` label is a deliberate hold. The merge step and the pre-check wait (no verdict, no fix round, no auto-resume, no `stuck` /
`needs-orchestrator`), nothing is ever merged, and when the label comes off the next pass goes on by itself. The real runner run; only GitHub, git and the models
are fakes. Run: python3 tools/runner/test_6838_pr_hold.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
sys.argv.append("--dry-run")
import runner as R, precheck as P, review_log, prfake

H = "a" * 40
HELD = [{"name": "blocked"}]
PR = {"state": "OPEN", "isDraft": False, "labels": HELD, "body": "Summary\nFixes #7", "mergeable": "MERGEABLE", "files": [], "title": "t", "baseRefName": R.BRANCH,
      "headRefOid": H, "statusCheckRollup": [{"name": "tools", "workflowName": "tests", "status": "COMPLETED", "conclusion": "SUCCESS"}]}
GH, LABELS, SAID = [], [], []
R.ghcache.budget.level = lambda *a, **k: "normal"
R.flaky_rerun = lambda *a, **k: {}
R.set_labels = lambda n, add=(), remove=(): LABELS.append((n, list(add), list(remove))) or True
R.log_to = lambda log, t: SAID.append(t)
R.tell_orchestrator = SAID.append
R.stat = lambda *a, **k: None
R.head_oid_live = R.head_oid = lambda pr: H
R.pending_answer = lambda n: False
fake = prfake.gh(lambda: PR)
def gh(*a, **k):
    GH.append(a)
    if a[:2] == ("pr", "merge"): return 0, ""
    return fake(*a, **k)
R.gh = gh
R.remote.pr_where = lambda n, run=None: (5, "lane/7", R.REPO)
R.carry_main_moves = lambda pr, br, wt, sha, log=None: sha
def merges(): return [c for c in GH if c[:2] == ("pr", "merge") and "--disable-auto" not in c]
INFO = {"pr": 5, "sha": H, "mergeable": "MERGEABLE", "verdict": "VERDICT: PASS", "test": "", "ci_red": []}
lookup = lambda n: dict(INFO)
C = [{"number": 7, "labels": ["ready-for-agent"]}]
hold = R._resume_file(7, "pr_hold")
review_log.record(5, H, "opus", "medium", "review", "pass", R.RUNS)

def released():
    """The label is read again at the next look (not from the short cache)."""
    hold.write_text(json.dumps({**json.loads(hold.read_text()), "checked": 0}))

# ---- 1. the merge step: a `blocked` PR is a wait, never a refusal (rc 7 = 'merge step failed' = stuck) and never a merge ----
for labels in (HELD, [{"name": "owner-merge"}, *HELD]):      # also a Tier R PR: no card and no approver while it is held
    PR["labels"] = labels; GH.clear(); asked = []
    R.APPROVER_ASK = R.MERGE_OK_POST = lambda *a, **k: asked.append(a)
    try: R._ci_integrate(7, "wt", None, None, H, 5, "lane/7"); raise AssertionError("a held PR is a wait")
    except R.PrHeld as e: held = e
    assert held.pr == 5 and not merges() and not asked, (GH, asked)
    assert any("--disable-auto" in c for c in GH), "an armed auto-merge of a held PR is taken off"

# the guard itself is not weakened: every merge path still refuses the label
refusal = __import__("merge").merge_refusal
assert refusal(json.dumps({"labels": HELD})) == "PR has label blocked"
assert refusal(json.dumps({"labels": HELD}), allow_owner=True) == "PR has label blocked"
# the label can appear between the merge-OK read and the guard: still a wait
real_wait, R.merge_ok_wait = R.merge_ok_wait, lambda *a, **k: None
R.HIS_REASON = lambda pr, log=None: ""
PR["labels"] = HELD; GH.clear()
try: R._ci_integrate(7, "wt", None, None, H, 5, "lane/7"); raise AssertionError("held")
except R.PrHeld: pass
assert not merges()
# ... or while the CI of the head is awaited: the guard asked right before the merge makes it a wait too
seen = []
saved = R.merge_block, R.ci_merge, R.mech_update, R.queue_merge_hold
R.merge_block = lambda pr, log=None, sha="": seen.append(1) or ("" if len(seen) == 1 else "PR has label blocked")
R.mech_update = lambda *a, **k: (0, "", "")
R.queue_merge_hold = lambda *a, **k: None
R.ci_merge = lambda get_checks, rerun, merge, *a, **k: (merge(), ("timeout",))[1]
PR["labels"] = []; GH.clear()
try: got = R._ci_integrate(7, "wt", None, None, H, 5, "lane/7"); raise AssertionError(f"held, got {got}")
except R.PrHeld: pass
assert len(seen) == 2 and not merges()
R.merge_block, R.ci_merge, R.mech_update, R.queue_merge_hold = saved
R.merge_ok_wait = real_wait

# ---- 2. the whole run: WAITING, lane freed, no `blocked` / `stuck` / `needs-orchestrator`, no auto-resume counted ----
PR["labels"] = HELD; LABELS.clear(); GH.clear()
got = R.pr_held_wait(7, "pack", held, None)
assert got.startswith("WAITING:") and "blocked" in got, got
assert not any({"blocked", "stuck", "needs-orchestrator"} & set(add) for _, add, _ in LABELS), LABELS
assert any("in-progress" in rm and "ready-for-agent" in add for _, add, rm in LABELS), LABELS
assert R.open_pr_resumes(C, lookup) == [] and R.pr_waits(7, lookup=lookup) is True, "no start while held"
assert R.auto_resume([{"number": 7, "labels": ["ready-for-agent"]}], lookup, R.set_labels, None, None) == [] and not R._resume_file(7, "resumes").exists()
src = open(R.__file__, encoding="utf-8").read()
assert src.index("except (TesterHeld, PrHeld) as e") <src.index("    except Blocked as e:\n        if starts.hit(n)"), "the run's own handler comes before the Blocked one"

# ---- 3. the label comes off: the next pass starts the merge step by itself ----
PR["labels"] = []; released()
assert R.pr_waits(7, lookup=lookup) is False and not hold.exists()
assert R.open_pr_resumes(C, lookup) == C and R.take_resume(7) == "merge"

# an unreadable PR keeps the hold; a closed or merged one drops it
PR["labels"] = HELD; R.pr_held_wait(7, "pack", held, None); released()
R.gh = lambda *a, **k: (1, "read failed")
assert R.held_pr(7) is True and hold.exists()
R.gh = gh; released(); PR["state"] = "CLOSED"
assert R.held_pr(7) is False and not hold.exists()
PR["state"] = "OPEN"

# ---- 4. the pre-check: a held PR is a wait, whatever else is wrong with it: no verdict, no fix round ----
bad = {**PR, "body": "no link", "statusCheckRollup": [{"name": "tests", "status": "COMPLETED", "conclusion": "FAILURE"}]}
assert P.held(bad) and not P.held({**bad, "labels": [{"name": "pack"}]})
assert P.review_gate(bad, 7)[0] == "wait" and P.run(bad, 7) is None
assert P.review_gate({**bad, "labels": []}, 7)[0] == "fix", "the other half: without the label it is sent back as before"
assert P.refs_rewrite(bad, 7, None) is None
good, PR_ = dict(PR), PR
PR = bad
try: R.precheck_text(7, 5); raise AssertionError("held")
except R.PrHeld as e: assert e.pr == 5
assert not [c for c in GH if c[:2] == ("pr", "comment")], "no verdict posted"
PR = {**good, "labels": []}
assert R.precheck_text(7, 5) is None, "the label is off: the review starts"

# ---- 5. the other waits see the hold file too ----
PR = PR_; PR["labels"] = HELD; R.pr_held_wait(7, "pack", held, None)
assert R._held_file(7) and R.cache_fresh(7) is False

# ---- 6. a held PR with a red check at the merge step: a wait, no CI fix round and no merge try ----
RED = [{"name": "tools", "workflowName": "tests", "status": "COMPLETED", "conclusion": "FAILURE"}]
PR = {**good, "labels": HELD, "statusCheckRollup": RED}
R.not_here = lambda: ""
tried = []
def red_step(): return R.red_integrate(7, 5, None, "h" * 40, {}, lambda: tried.append(1) or (0, ""))      # prfake's REST head
GH.clear()
try: got = red_step(); raise AssertionError(f"held, got {got}")
except R.PrHeld: pass
assert not tried and any("--disable-auto" in c for c in GH)
PR["labels"] = []
assert red_step()[0] == 6, "the other half: without the label the red head goes to the fix round"

# ---- 7. a held head with no review PASS: a wait, not rc 9 (a re-review) ----
PR = {**good, "labels": HELD}
for sha in ("", "b" * 40):
    try: got = R._ci_integrate(7, "wt", None, None, sha, 5, "lane/7"); raise AssertionError(f"held, got {got}")
    except R.PrHeld: pass
PR["labels"] = []
assert R._ci_integrate(7, "wt", None, None, "b" * 40, 5, "lane/7")[0] == 9

# ---- 8. a held PR whose head has a FIX verdict, no hold file yet: no fix round starts, no auto-resume counted ----
hold.unlink(missing_ok=True); R._resume_file(7, "resume").unlink(missing_ok=True); R._resume_file(7, "resumes").unlink(missing_ok=True)
assert R.pr_resume_info({**good, "number": 5})["held"] and "held" not in R.pr_resume_info({**good, "number": 5, "labels": []})
fixinfo = lambda n: {**INFO, "verdict": "VERDICT: FIX", "held": True}
assert R.open_pr_resumes(C, fixinfo) == [] and R.pr_waits(7, lookup=fixinfo) is True and not R._resume_file(7, "resume").exists()
blocked_task = [{"number": 7, "labels": ["blocked"]}]
said = []
assert R.auto_resume(blocked_task, fixinfo, R.set_labels, lambda n, t: said.append(t), said.append) == []
assert not said and not R._resume_file(7, "resumes").exists()

# ---- 9. the label coming off ends the 30 min throttle at once: it is part of the wait fingerprint's gate ----
saved = R.resume_lookup, R.MERGE_OK, R.APPROVER_STUCK, R._approved_for
R.MERGE_OK = R.APPROVER_STUCK = lambda *a, **k: ""
R._approved_for = lambda *a, **k: False
def gate_of(info):
    R.resume_lookup = lambda n: info
    return json.loads(R.wait_fp(7))["gate"]
assert gate_of({**INFO, "held": True}) != gate_of(INFO)
R.resume_lookup, R.MERGE_OK, R.APPROVER_STUCK, R._approved_for = saved
print("ok #6838")
