"""#3500 the merge card of a change the Opus merge approver REJECTED says so, says why, and recommends 'not now'.
Acceptance, each with its test below:
 1. the card names the code review and the merge approver with two different Hebrew names
 2. a rejected change shows the approver's reason in one plain Hebrew sentence
 3. a rejected change lists 'not now' first and marks it recommended; a card that was not rejected keeps today's order
 4. answer numbers still record the right answer after the order change: choosing 'not now' never opens the gate
 5. both cards are covered here (rejected and not rejected)
Run: python3 tools/runner/test_merge_card_rejected.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import sys
sys.argv.append("--dry-run")
import runner as R, console_mirror as CM, qwin as QW, merge_ok as M, approver as A, owner_why as OW
M.card_allowed = lambda *a, **k: True      # #5299: these cases are a money / key PR (the only kind that still gets a card; test_5299_no_merge_card.py)

H1 = "a" * 40
REPO = "o/r"
REJ_COMMENT = {"body": "השינוי מוסיף שליחה חדשה של נתונים החוצה. זה לא נראה בטוח עדיין.\napprover PR #7 head " + H1 + " REJECT 0123456789abcdef", "author": {"login": "igalgerman"}}

# ---- 1) two different Hebrew names ----
assert M.REVIEW_NAME != M.APPROVER_NAME and "עצמאית" not in M.REVIEW_NAME + M.APPROVER_NAME
ok_card = M.question(7, H1, "t", "VERDICT: PASS", REPO)
rej_card = M.question(7, H1, "t", "VERDICT: PASS", REPO, why=M.rejection_why("השינוי מוסיף שליחה חדשה של נתונים החוצה"))
for c in (ok_card, rej_card):
    first = c.split("\n")[0]
    assert f"{M.REVIEW_NAME}: PASS" in first and "בדיקה עצמאית" not in c and "הבודק העצמאי" not in c, first
assert M.APPROVER_NAME in rej_card.split("\n")[0] and M.REVIEW_NAME not in M.WHY_REJECTED, "the rejection is the approver's, not the review's"
assert M.is_merge_ok(rej_card) and M.mark_of(rej_card) == (7, H1)

# ---- 2) the approver's reason: one plain sentence ----
assert A.reason_sentence(REJ_COMMENT) == "השינוי מוסיף שליחה חדשה של נתונים החוצה", A.reason_sentence(REJ_COMMENT)
assert A.reason_sentence({"body": ""}) == "" and A.reason_sentence(None) == ""
long = {"body": "א" * 400 + ". עוד משפט.\napprover PR #7 head " + H1 + " REJECT 0123456789abcdef"}
assert len(A.reason_sentence(long)) <= 160
why = M.rejection_why("השינוי מוסיף שליחה חדשה של נתונים החוצה.")
assert why == M.WHY_REJECTED + ": השינוי מוסיף שליחה חדשה של נתונים החוצה" and M.rejection_why("") == M.WHY_REJECTED
assert "השינוי מוסיף שליחה חדשה של נתונים החוצה" in rej_card.split("\n")[0] and rej_card.split("\n")[0].count(". 1)") == 1, rej_card
assert M.is_rejection(why) and M.is_rejection(rej_card) and not M.is_rejection(ok_card)
assert M.is_rejection("הבודק העצמאי (Opus) דחה את השינוי"), "a card posted before this change still counts as the rejection card"
assert R.APPROVER_WHY_HE["rejected"] == M.WHY_REJECTED
assert OW.merge_fields(rej_card)[1].startswith(M.WHY_REJECTED), "the console 'why you' line carries the rejection and its reason"
assert OW.merge_fields(ok_card)[0].startswith("סקירת הקוד") or M.REVIEW_NAME in OW.merge_fields(ok_card)[0], OW.merge_fields(ok_card)

# ---- 3) the order ----
assert QW.headline({"text": ok_card})[1] == [M.OK, M.LATER], "a change that was not rejected keeps today's order"
rej_opts = QW.headline({"text": rej_card})[1]
assert rej_opts == [M.LATER + " " + M.RECOMMENDED, M.OK], rej_opts
plr = CM.question_payload({"key": "kk", "text": rej_card, "at": "2030-01-01T00:00:00Z"}, "infra", REPO)
assert plr["options"] == [M.LATER, M.OK] and plr["recommended"] == M.LATER, plr          # the console star goes to 'not now'; its answer text is the plain option
plo = CM.question_payload({"key": "kk", "text": ok_card, "at": "2030-01-01T00:00:00Z"}, "infra", REPO)
assert plo["options"] == [M.OK, M.LATER] and "recommended" not in plo, plo

# ---- 4) answers: the text, never the position, decides; 'not now' never opens the gate ----
def gate(answer):
    qc = {"body": rej_card}
    return M.gate_open(7, H1, [5], {5: []}, [qc], lambda n, ics, qcs: [answer])
assert gate(M.OK) is True
for a in (M.LATER, M.LATER + " " + M.RECOMMENDED, "1", "2", "", M.LATER + " (inspector chat)"):
    assert gate(a) is False, a
assert gate(M.OK + " (inspector chat)") is True
assert QW.question_back("1", rej_card) is False and QW.question_back("מה זה?", rej_card) is True
assert [M.plain_option(o) for o in QW.headline({"text": rej_card})[1]] == [M.LATER, M.OK] and [M.plain_option(o) for o in QW.headline({"text": ok_card})[1]] == [M.OK, M.LATER]
assert M.plain_option(M.LATER + " " + M.RECOMMENDED) == M.LATER == M.plain_option(M.LATER) and M.plain_option(M.OK) == M.OK

# ---- the live-card checks follow the new wording ----
assert M.WHY_REJECTED in rej_card and M.is_rejection(rej_card)
q = {"key": "k1", "text": ok_card, "gates": [5]}
done = []
retired = M.retire_stale([q], lambda pr, repo: ("OPEN", H1), lambda k, t: done.append(k) or True, carried={}, rejected=lambda pr, h, g: True, escalate=lambda q, pr, h: "new")
assert retired == ["k1"], retired
done.clear()
q2 = {"key": "k2", "text": rej_card, "gates": [5]}
assert M.retire_stale([q2], lambda pr, repo: ("OPEN", H1), lambda k, t: done.append(k) or True, carried={}, rejected=lambda pr, h, g: True, escalate=lambda q, pr, h: "new") == [], "a card that says the approver rejected stays"
assert M.post_refusal(7, H1, "VERDICT: PASS", why, lambda: ("OPEN", H1), lambda: True) == "", "the rejection card (with its reason) is posted even though the approver rejected"

# ---- the reason is read from the approver's own comment on the PR ----
R.gh = lambda *a, **k: (0, '{"comments": [' + __import__("json").dumps(REJ_COMMENT) + "]}")
R._approver_code = lambda pr, head, issues: "0123456789abcdef"
R._trusted = lambda c: True
assert M.rejection_reason(7, H1, [5]) == "השינוי מוסיף שליחה חדשה של נתונים החוצה"
R._approver_code = lambda pr, head, issues: ""
assert M.rejection_reason(7, H1, [5]) == "", "no approver run of ours: nothing invented"
assert R.approver_why(7, H1, [5], "no answer") == R.APPROVER_WHY_HE["no answer"]
R._approver_code = lambda pr, head, issues: "0123456789abcdef"
assert R.approver_why(7, H1, [5], "rejected") == M.rejection_why("השינוי מוסיף שליחה חדשה של נתונים החוצה")
print("ok #3500 merge card of a rejected change: names, reason, order, answers")
