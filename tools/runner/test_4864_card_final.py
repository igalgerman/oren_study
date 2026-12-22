"""#4864 a merge-OK card only for a final PR: PASS on exactly this head, every check green, no FIX / TEST: FAIL after the PASS, the tester's PASS where needed.
Run: python3 tools/runner/test_4864_card_final.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import sys
sys.argv.append("--dry-run")
import runner as R, merge_ok as M, owner_q as OQ
M.card_allowed = lambda *a, **k: True      # #5299: these cases are a money / key PR (the only kind that still gets a card; test_5299_no_merge_card.py)

H1 = "a1" * 20
ME = {"login": "igalgerman"}
GREEN = [{"name": "tests", "status": "COMPLETED", "conclusion": "SUCCESS", "workflowName": "tests", "startedAt": "2030-01-01T00:00:00Z"}]

def pj(comments=("VERDICT: PASS",), checks=GREEN, head=H1, draft=False, mergeable="MERGEABLE", files=("tools/runner/x.py",)):
    return {"headRefOid": head, "isDraft": draft, "mergeable": mergeable, "statusCheckRollup": list(checks),
            "commits": [{"committedDate": "2030-01-01T00:00:00Z"}], "files": [{"path": f} for f in files],
            "comments": [{"body": b, "createdAt": f"2030-01-01T00:0{i + 1}:00Z", "author": ME} for i, b in enumerate(comments)]}

# ---- the pure check, one reason each ----
assert M.not_final(pj(), H1) == "", M.not_final(pj(), H1)
assert M.not_final(pj(comments=("VERDICT: PASS-NOTES small nit",)), H1) == ""
assert "moved" in M.not_final(pj(head="b2" * 20), H1)
assert "draft" in M.not_final(pj(draft=True), H1)
assert "conflicts" in M.not_final(pj(mergeable="CONFLICTING"), H1)
assert "CI" in M.not_final(pj(checks=[]), H1), "no checks yet is not green"
assert "CI" in M.not_final(pj(checks=[{**GREEN[0], "status": "IN_PROGRESS", "conclusion": ""}]), H1), "a pending check is not green"
assert "CI" in M.not_final(pj(checks=[{**GREEN[0], "conclusion": "FAILURE"}]), H1), "a red check is not green"
assert "fix is pending" in M.not_final(pj(comments=("VERDICT: PASS", "VERDICT: FIX head a1a1a1a: the approver found a gap")), H1), "a FIX after the PASS"
assert "fix is pending" in M.not_final(pj(comments=()), H1), "no review of this head"
assert M.not_final(pj(comments=()), H1, carried="VERDICT: PASS") == "", "a PASS carried in the review log (only main merged in) counts"
assert "TEST: FAIL" in M.not_final(pj(comments=("VERDICT: PASS\nTEST: T2", "TEST: FAIL head a1a1a1a: the screen does not open")), H1)
assert "tester" in M.not_final(pj(comments=("VERDICT: PASS\nTEST: T2",), files=("oren2/a.js",)), H1), "a level that needs the tester and no TEST: PASS"
assert M.not_final(pj(comments=("VERDICT: PASS\nTEST: T2", "TEST: PASS head a1a1a1a")), H1) == ""
assert M.not_final(None, H1) == "the PR could not be read"

# ---- ensure_item reads it only right before a NEW card, and posts nothing when not final ----
posted, reads = [], []
OQ.post = lambda *a, **k: posted.append(a) or "url"
M.card_info = lambda pr: ("ok", "area", "plain")
M._read_ok = lambda pr, head: None
M.auto_carry_live = lambda *a, **k: None
args = dict(live=lambda: ("OPEN", H1), existing=[], conflicting=lambda: False, rejected=lambda: False, answered=lambda: False)
M.FINAL = lambda pr, head: reads.append(pr) or "CI is not all green on this head (red, pending or none)"
assert M.ensure_item(31, [5], H1, "t", "VERDICT: PASS", "o/r", **args) == "" and posted == [] and reads == [31], "not final: no card, nothing recorded"
assert f"31:{H1}" not in (OQ._state().get("merge_ok") or {})
M.FINAL = lambda pr, head: None
assert M.ensure_item(31, [5], H1, "t", "VERDICT: PASS", "o/r", **args) is None and posted == [], "unreadable: no card, the next pass asks again"
M.FINAL = lambda pr, head: reads.append(pr) or ""
assert M.ensure_item(31, [5], H1, "t", "VERDICT: PASS", "o/r", **args) == "url" and len(posted) == 1, "final: the card"
reads.clear()
assert M.ensure_item(31, [5], H1, "t", "VERDICT: PASS", "o/r", **args) == "url" and len(posted) == 1 and reads == [], "a known card costs no read"
print("ok #4864 merge card only for a final PR")
