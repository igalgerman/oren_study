"""#5429 (from #5424): `owner_q.py gate #n --pr N` answers like the merge guard for the PR's current head, and the guard's CLOSED refusal names the card it waits for.
Real merge guard (runner.merge_block) and owner_q over fake GitHub reads. Run: python3 tools/runner/test_5424_gate_same_answer.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import contextlib, io, json, sys
sys.argv.append("--dry-run")
import runner as R, owner_q as OQ, merge_ok as M, mergegap as MG

H1, H2 = "a" * 40, "b" * 40
BOT, OWNER = "oren-study-bot", "igalgerman"
APPROVED = [True]
R.APPROVER_OK = lambda *a, **k: APPROVED[0]
R.APPROVER_ASK = R.AUTO_OK = lambda *a, **k: False
R.approver_head_rejected_why = lambda *a, **k: ""
R.REVIEW_OK = lambda *a, **k: True          # the model gate is not under test here
R.HIS_REASON = lambda pr, log=None: ""      # #6493: tested in test_6493_owner_gate.py
R.stack_refusal = lambda issues, **k: ""
R.ISSUE_LABELS = lambda n, log=None: []
M.auto_carry_live = lambda *a, **k: False

def com(body, who=BOT, at="2030-01-01T00:00:00Z"): return {"body": body, "author": {"login": who}, "createdAt": at}
def card(head):
    text = M.question(7, head, "t", "PASS", "o/r"); key = OQ.key_of("#5", text)
    return key, com(OQ.body(key, "#5", text, gates=(5,)), OWNER)
k1, q1 = card(H1); k2, q2 = card(H2)
def chat(key, answer=M.OK): return {key: {"answer": answer, "final": True, "at": "2030-01-02T00:00:00Z"}}      # the inspector chat's record

QCS, ICS, PR = [], [], {}
LOCAL = {}
def world(qcs, local=None, labels=("owner-merge",), head=H2, approved=True):
    global QCS, ICS
    QCS, ICS = qcs, []; APPROVED[0] = approved; LOCAL.clear(); LOCAL.update(local or {})
    PR.clear(); PR.update({"isDraft": False, "labels": [{"name": x} for x in labels], "body": "Fixes #5", "files": [], "headRefName": "lane/5", "headRefOid": head})
R.gh = lambda *a, **k: (0, json.dumps(PR))
OQ.gate_read = lambda n, *a, **k: (None, None) if QCS is None else (ICS, QCS)
OQ.local_chat = lambda: dict(LOCAL)

def cli(*argv):
    out = io.StringIO(); out.reconfigure = lambda **k: None
    with contextlib.redirect_stdout(out): rc = OQ.main(list(argv))
    return rc, out.getvalue()

def both(want, what):
    """The guard and the command give the same answer."""
    why = R.merge_block(7); rc, out = cli("gate", "#5", "--pr", "7")
    got_guard = "open" if why == "" else "error" if R.unreadable_gate(why) else "closed"
    got_cli = {0: "open", 1: "closed", 2: "error"}[rc]
    first = {"open": "OPEN:", "closed": "CLOSED:", "error": "unreadable"}[got_cli]
    assert out.startswith(first), (what, out)
    assert got_guard == got_cli == want, (what, got_guard, got_cli, why, out)
    return why

# a yes from the inspector chat on the CURRENT head's card: both open (approver path and Tier R merge-OK path)
for approved in (True, False):
    world([q1, q2], chat(k2), approved=approved); both("open", f"current yes, approved={approved}")
# #3913 shape: a yes on an OLDER head's card only, the current head's card unanswered: both closed
for approved in (True, False):
    world([q1, q2], chat(k1), approved=approved); both("closed", f"older yes only, approved={approved}")
assert cli("gate", "#5")[1].startswith("OPEN: "), "plain gate is unchanged: it answers about the task"
# a PR with no owner label: both as the guard decides
world([q2], labels=()); both("closed", "plain head, unanswered")
world([q2], chat(k2), labels=()); both("open", "plain head, answered")
world([], labels=()); both("open", "no owner question")
# a failed read: unreadable (exit 2), never OPEN or CLOSED
world(None); both("error", "gate read failed")
world([q2], labels=()); _gh = R.gh; R.gh = lambda *a, **k: (1, "HTTP 502"); both("error", "PR read failed"); R.gh = _gh

# the refusal names the PR, the head, the card it waits for and the --pr command; mergegap still recognises it; stable between passes
world([q1, q2], chat(k1)); why = R.merge_block(7)
for part in ("the owner gate of #5 is CLOSED", "PR #7", H2[:7], k2, "owner_q.py gate '#5' --pr 7"):
    assert part in why, (part, why)
assert "no owner_q answer" not in why, why
assert why == R.merge_block(7), "the same text on every pass for one head"
assert MG.owner_refusal("REFUSED: PR #7: " + why) and R.gate_closed_wait(why), why
# no card yet: still says CLOSED, the PR, the head and the command
world([q1], labels=()); why = R.merge_block(7)
assert "the owner gate of #5 is CLOSED" in why and "PR #7" in why and "--pr 7" in why, why
print("ok")
