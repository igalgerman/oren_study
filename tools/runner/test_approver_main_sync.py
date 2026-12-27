"""#3830 canary step 'merge': a PR whose head moves only by the runner's own merge of main must not wait for TWO sequential Opus approver runs.
(a) the main-sync happens BEFORE the approver is asked, so the one approver run judges the up-to-date head;
(b) a head held for the approver while main moves on is released once, so the run syncs and the NEW head gets its own approver at once.
The gates are not weakened: the new head still needs its own approval. Run: python3 tools/runner/test_approver_main_sync.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
sys.argv.append("--dry-run")
import runner as R

H1, H2 = "a" * 40, "b" * 40
PR = {"labels": [], "body": "Fixes #5", "title": "canary", "headRefOid": H1, "isDraft": False, "files": [], "headRefName": "lane/5", "baseRefName": "main", "comments": []}
def fake_gh(*a, **k):
    if a[:2] == ("pr", "view"):
        want = a[a.index("--json") + 1].split(",")
        return 0, json.dumps({k_: PR.get(k_) for k_ in want})
    if a[:2] == ("pr", "checks"): return 0, json.dumps([{"name": "tests", "bucket": "pass"}])
    if a[:2] == ("issue", "view"): return 0, json.dumps({"labels": []})
    return 0, ""
R.gh = fake_gh
R.HIS_FILE_RENAMED = lambda pr, log=None: False      # #5299: tested in test_5299_no_merge_card.py
R.time.sleep = lambda s: None
asked, order = [], []
R.APPROVER_ASK = lambda pr, sha, issues, d, log=None: order.append("ask") or asked.append((pr, sha)) or True
R._approver_code = lambda pr, head, issues: "0123456789abcdef" if (pr, head) in asked else ""    # a head has an approver code once it was asked
R._approved_for = lambda pr, sha, issues: False                         # nobody approved yet
R.REVIEW_OK = lambda pr, sha: False                                     # a Sonnet (canary) review: only the approver can clear the head
R.MERGE_OK = lambda *a: "closed"
R.held_red = lambda pr, log=None: []
R.merge_rules_where_pc = lambda: True
R.carry_main_moves = lambda pr, br, wt, sha, log=None: sha

behind = [0]
R.BEHIND_BY = lambda pr, sha: behind[0]
def run_ci(update_result, pre=()):
    asked.clear(); order.clear(); upd = []; asked.extend(pre)       # pre = heads whose approver was asked on an earlier pass
    R.mech_update = lambda pr, br, log=None: order.append("update") or upd.append(pr) or update_result.pop(0)
    try: return R._ci_integrate(5, "wt", None, None, H1, 7, "lane/5"), upd
    except R.MergeOkWaiting as e: return e, upd

# (a) main moved before the approver was asked: update first, ONE approver run, for the NEW head only
e, upd = run_ci([(0, "", H2), (0, "", "")])
assert isinstance(e, R.MergeOkWaiting) and e.model and e.sha == H2, e
assert asked == [(7, H2)], asked                                        # never an approver run for the head that was just replaced
assert order[:2] == ["update", "ask"], order                           # the sync came BEFORE the ask
# the new head still needs its own approval: not approved -> never through
assert not R.model_gate_cleared(7, H2, [5])

# up to date: the approver is asked for the reviewed head, as before
e, upd = run_ci([(0, "", "")])
assert isinstance(e, R.MergeOkWaiting) and e.sha == H1 and set(asked) == {(7, H1)}, (e, asked)   # (the real ask is once per head by its marker)

# a conflict in another file: to the resolver (rc 2), no approver run
e, upd = run_ci([(2, "CONFLICT x", "")])
assert e == (2, "CONFLICT x") and asked == [], (e, asked)

# an already approved head merges its way as before (no early update, the gate is open)
R._approved_for = lambda pr, sha, issues: True
asked.clear(); upd = []; R.mech_update = lambda *a, **k: upd.append(1) or (0, "", "")
R.merge_ok_wait(7, H1, update=lambda: upd.append(2) or (0, "", ""))
assert asked == [] and 2 not in upd, (asked, upd)
R._approved_for = lambda pr, sha, issues: False
print("ok #3830 (a) main-sync before the approver ask")

# (b) a head held for the approver while main moved on: released ONCE per head, the run syncs and asks for the new head
n = 55
hold = lambda: R.merge_ok_hold(n, R.MergeOkWaiting("x", pr=7, sha=H1, issues=[n], model=True))
R.APPROVER_STUCK = lambda *a: ""
hold(); assert R.held_merge_ok(n, {"sha": H1}) is True                  # main did not move: still held
behind[0] = 3
assert R.held_merge_ok(n, {"sha": H1}) is False and not R._resume_file(n, "merge_ok_hold").exists(), "main moved: released"
hold(); assert R.held_merge_ok(n, {"sha": H1}) is True, "released only once per head (no loop when the sync changes nothing)"
R._resume_file(n, "merge_ok_hold").unlink(); R._resume_file(n, "behind_released").unlink()
behind[0] = None                                                        # unreadable: stays held
hold(); assert R.held_merge_ok(n, {"sha": H1}) is True
R.merge_ok_hold(n, R.MergeOkWaiting("x", pr=7, sha=H1, issues=[n], model=True, kind="FLOW"))   # a moved kind: its own rule, same release (the approver of an old head is moot)
behind[0] = 2; assert R.held_merge_ok(n, {"sha": H1}) is False
print("ok #3830 (b) a held approver wait is released once when main moves")

# (b2) the pass after the release: the old head already has its approver, main moved -> the run SYNCS and the NEW head is asked and held
behind[0] = 3
e, upd = run_ci([(0, "", H2), (0, "", "")], pre=[(7, H1)])         # the old head's approver was asked earlier (it has a code)
assert upd and isinstance(e, R.MergeOkWaiting) and e.model and e.sha == H2 and asked[-1] == (7, H2), (upd, e, asked)
assert order == ["update", "ask"], order                               # the sync, then the ask for the new head
# the sync changes nothing although behind: no loop, it waits for the old head's approver as before
e, upd = run_ci([(0, "", "")], pre=[(7, H1)])
assert upd and isinstance(e, R.MergeOkWaiting) and e.sha == H1 and set(asked) == {(7, H1)}, (e, asked)   # (the real ask is once per head by its marker)
# not behind: no update while the old head's approver runs
behind[0] = 0
e, upd = run_ci([(0, "", H2)], pre=[(7, H1)])
assert upd == [] and e.sha == H1, (upd, e)
print("ok #3830 (b2) after the release the run syncs and asks for the new head")
