"""#5428 (was #5423): a PR whose current head needs no owner OK is not held by a merge-OK card the runner retired for an older head.
Real merge guard (runner.merge_block) and owner_q gate over fake GitHub reads. Run: python3 tools/runner/test_5423_retired_card.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
sys.argv.append("--dry-run")
import runner as R, owner_q as OQ, merge_ok as M
M.CARD_ALLOWED = lambda *a: True      # #5299: an owner-only change; which changes are the owner's: test_5299_no_merge_card.py

H1, H2 = "a" * 40, "b" * 40
BOT, OWNER = "oren-study-bot", "igalgerman"
R.APPROVER_OK = R.APPROVER_ASK = R.AUTO_OK = lambda *a, **k: False
R.REVIEW_OK = lambda *a, **k: True          # the model gate is not under test here
R.HIS_REASON = lambda pr, log=None: ""      # #6493: tested in test_6493_owner_gate.py
R.stack_refusal = lambda issues, **k: ""
R.MERGE_OK = lambda pr, head, issues: "closed"
R.STANDING = lambda pr, head, issues: "closed"
R.ISSUE_LABELS = lambda n, log=None: []

def com(body, who=BOT, at="2030-01-01T00:00:00Z"): return {"body": body, "author": {"login": who}, "createdAt": at}
def card(pr, head, issues=(5,), text=""):
    text = text or M.question(pr, head, "t", "PASS", "o/r")
    key = OQ.key_of("#5", text)
    return key, com(OQ.body(key, "#5", text, gates=issues), OWNER)
def retired(key, who=BOT): return com(f"ANSWERED owner-q:{key} retired: PR conflicts with main (#4417)\n{OQ.MARK}", who)
def rec(key, text): return com(OQ.answer_body(key, text))

QCS, ICS, PR = [], [], {}
def pr(labels=(), head=H2):
    PR.clear(); PR.update({"isDraft": False, "labels": [{"name": x} for x in labels], "body": "Fixes #5", "files": [], "headRefName": "lane/5", "headRefOid": head})
R.gh = lambda *a, **k: (0, json.dumps(PR))
OQ.gate_read = lambda n, *a, **k: (None, None) if QCS is None else (ICS, QCS)

def block(qcs, ics=()):
    global QCS, ICS
    QCS, ICS = qcs, list(ics)
    return R.merge_block(7)

closed = lambda why: "owner gate of #5 is CLOSED" in why
k1, q1 = card(7, H1)
gone = retired(k1)
pr()

# ---- 1: retired on conflict, resolved head, no owner reason: not held; with an owner reason: still held, and a new card is asked ----
assert block([q1, gone]) == "", block([q1, gone])
assert closed(block([q1])), "an open card of an old head still counts"
pr(["no-automerge"])
assert block([q1, gone]).startswith("PR has label no-automerge"), block([q1, gone])
posted = []
M.ensure_item(7, [5], H2, "t", "VERDICT: PASS", "o/r", existing=[q1, gone], live=lambda: ("OPEN", H2), rejected=lambda: False,
              post=lambda w, text, **k: posted.append(text) or "url")
assert len(posted) == 1 and H2 in posted[0], posted
pr()
k2, q2 = card(7, H2)
assert closed(block([q2, retired(k2)])), "a retired card of the CURRENT head keeps today's behaviour"
M.carry(7, H1, H2)
assert closed(block([q1, gone])), "a card carried forward to this head is a card of this head"
s = OQ._state(); s["merge_carry"] = {}; OQ._save(s)

# ---- 2: the owner's 'no' / 'not now' on the old card, on GitHub or only noted locally ----
for no in ("לא", M.LATER):
    assert closed(block([q1, gone], [rec(k1, no)])), no
    M.note_answer(7, H1, no, key=k1)
    assert closed(block([q1, gone])), "noted locally: " + no
    s = OQ._state(); s["merge_answers"] = {}; OQ._save(s)

# ---- 3: an approver REJECT of the current head; another unanswered gated question ----
_why = R.approver_head_rejected_why
R.approver_head_rejected_why = lambda pr_, head, issues, cs=None: f"the Opus approver rejected head {head[:7]}" if head == H2 else ""
assert block([q1, gone]) == f"the Opus approver rejected head {H2[:7]}", block([q1, gone])
M.carry(7, H2, "c" * 40); pr(head="c" * 40)
assert block([q1, gone]) == f"the Opus approver rejected head {H2[:7]}", "the head it was carried from"
s = OQ._state(); s["merge_carry"] = {}; OQ._save(s); pr()
R.approver_head_rejected_why = _why
_, rj = card(7, H1, text=M.question(7, H1, "t", "PASS", "o/r", M.WHY_REJECTED))
rkey = OQ.KEY_RE.search(rj["body"])[1]
assert block([rj, retired(rkey)]) == "", "a retired rejection card of an older head does not hold"
_, other = card(7, H2, text="which colour?")
assert closed(block([q1, gone, other])), "another unanswered question of the issue"

# ---- 4: only the App bot retires; unreadable reads refuse ----
for who in ("someone", OWNER):
    assert closed(block([q1, retired(k1, who)])), who
assert block(None).startswith("cannot read the owner gate"), block(None)

# ---- 5: a sibling PR's card under the same parent task ----
k8, q8 = card(8, H1)
assert block([q8, retired(k8)]) == "", block([q8, retired(k8)])
assert closed(block([q8])), "an open sibling card counts"

print("ok")
