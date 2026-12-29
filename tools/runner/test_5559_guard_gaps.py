"""#5559: three gaps left by the retired-card fix (#5428). Each case fails on the old code. Nothing that was refused is now allowed.
Run: python3 tools/runner/test_5559_guard_gaps.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
sys.argv.append("--dry-run")
import runner as R, owner_q as OQ, merge_ok as M

H1, H2 = "a" * 40, "b" * 40
BOT, OWNER = "oren-study-bot", "igalgerman"
R.APPROVER_OK = R.APPROVER_ASK = R.AUTO_OK = lambda *a, **k: False
R.REVIEW_OK = lambda *a, **k: True          # the model gate is not under test here
R.HIS_REASON = lambda pr, log=None: ""      # #6493: tested in test_6493_owner_gate.py
R.stack_refusal = lambda issues, **k: ""
R.MERGE_OK = R.STANDING = lambda pr, head, issues: "closed"
R.ISSUE_LABELS = lambda n, log=None: []

def com(body, who=BOT): return {"body": body, "author": {"login": who}, "createdAt": "2030-01-01T00:00:00Z"}
text = M.question(7, H1, "t", "PASS", "o/r"); k1 = OQ.key_of("#5", text)
q1 = com(OQ.body(k1, "#5", text, gates=(5,)), OWNER)
gone = com(f"ANSWERED owner-q:{k1} retired: PR conflicts with main (#4417)\n{OQ.MARK}")
QCS = [q1, gone]
PR = {"isDraft": False, "labels": [], "body": "Fixes #5", "files": [], "headRefName": "lane/5", "headRefOid": H2}
R.gh = lambda *a, **k: (0, json.dumps(PR))
OQ.gate_read = lambda n, *a, **k: ([], QCS)
def reset():
    p = OQ._state_path(); p.unlink(missing_ok=True)

# 1: a session merged main (H1 -> H2), no carry recorded: an approver REJECT of H1 still stops the merge, the carry is tried first
reset()
mark = R._approver_mark(7, H1, [5]); mark.parent.mkdir(parents=True, exist_ok=True); mark.write_text("c0de", encoding="utf-8")      # an approver ran on H1
tried = []
def carry_live(pr, head, qcs): tried.append(head); return M.carry(pr, H1, head)
_live, M.auto_carry_live = M.auto_carry_live, carry_live
_why, R.approver_head_rejected_why = R.approver_head_rejected_why, lambda pr, head, issues, cs=None: f"the Opus approver rejected head {head[:7]}" if head == H1 else ""
assert R.merge_block(7) == f"the Opus approver rejected head {H1[:7]}", R.merge_block(7)
assert tried and tried[0] == H2
M.auto_carry_live, R.approver_head_rejected_why = lambda *a, **k: False, _why

# 2: the local state file cannot be read: a locally noted 'no' may be in it, so every card is kept
reset()
assert R.merge_block(7) == "", "a readable (absent) state: the retired card of an older head is no gate"
OQ._state_path().parent.mkdir(parents=True, exist_ok=True); OQ._state_path().write_text("{broken", encoding="utf-8")
OQ.state_alarm = lambda msg: None
assert "owner gate of #5 is CLOSED" in R.merge_block(7), R.merge_block(7)
reset()

# 3: a failed read of the approver comments is unreadable (retried), not a refusal; and it still never allows the merge
R._pr_comments = lambda pr, log=None: None
R._head_codes = lambda pr, head, issues: ["c0de"]
why = R.approver_head_rejected_why(7, H2, [5])
assert why and R.unreadable_gate(why), why
got = R.merge_block(7)
assert got and R.unreadable_gate(got), got
print("ok")
