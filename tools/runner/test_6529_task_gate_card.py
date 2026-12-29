"""#6529: a PR whose TASK says it merges only with the owner's recorded answer gets a merge card tied to its head, whatever files it changes. The case is PR 6499 (task #6493): its files are the
Opus approver's (not on his fixed list), its review ended `PURPLE <merge it?> hold`, and his yes on the review question opened nothing. Acceptance, each with its part below:
 1. the merge card for the current head is made (PR 6499, a PR with plain files, a PR with a PASS)
 2. his yes on it opens the merge of that head only; a new head needs a new card
 3. no second question for a head that has a card or an answer
 4. a yes on the review question opens no merge and does not replace the card
 5. no approver approval and no standing approval stands in for his answer
Only GitHub is fake (the PR, the issues, the questions issue). Run: python3 tools/runner/test_6529_task_gate_card.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
sys.argv.append("--dry-run")
import runner as R, owner_q as OQ, merge_ok as M, mergegap as MG, watchdog as W

OQ.CHAT_STATE, OQ.STANDING_STATE = Path(TMP) / "qwin_chat.json", Path(TMP) / "qwin_standing.json"
OWNER, BOT = {"login": "igalgerman"}, {"login": "oren-study-bot"}
H1, H2 = "05f0085" + "1" * 33, "2" * 40
GATE = "This PR changes approval code: it merges only with the owner's own recorded answer on its card."      # the words of #6493
PURPLE = "TEST: T0\nVERDICT: PURPLE האם למזג את PR #6499, שמשנה את כללי אישור המיזוג, כך ששינוי ששייך לך לא יתמזג בלי תשובה שלך על הכרטיס? hold"
MERGE_FILES, PLAIN_FILES = ["tools/runner/merge.py", "tools/runner/merge_ok.py"], ["tools/x.py"]

# ---- the outside world ----
ISSUES, PRS, QCS, ICS = {}, {}, [], {}
def put(pr, n, head=H1, files=MERGE_FILES, verdict=PURPLE, gate=GATE, labels=()):
    ISSUES[n] = {"number": n, "labels": [{"name": l} for l in labels], "body": f"## Acceptance\n- [ ] x\n\n{gate}\n", "state": "open"}
    PRS[pr] = {"number": pr, "title": "t", "labels": [], "isDraft": False, "mergeable": "MERGEABLE", "state": "OPEN", "headRefOid": head, "headRefName": f"lane/{n}", "baseRefName": "main",
               "body": f"Fixes #{n}", "isCrossRepository": False, "autoMergeRequest": None, "updatedAt": "2026-12-29T06:14:00Z", "files": [{"path": f} for f in files],
               "statusCheckRollup": [{"name": "tests", "conclusion": "SUCCESS", "status": "COMPLETED"}], "commits": [{"oid": head, "committedDate": "2026-12-29T06:00:00Z"}],
               "comments": [{"body": verdict, "createdAt": "2026-12-29T06:13:40Z", "author": OWNER}]}
    return PRS[pr]
def move(pr, head, verdict=PURPLE):
    p = PRS[pr]; p["headRefOid"] = head
    p["commits"].append({"oid": head, "committedDate": "2026-12-29T10:00:00Z"}); p["comments"].append({"body": verdict, "createdAt": "2026-12-29T10:10:00Z", "author": OWNER})
def pick(d, a): return {k: d.get(k) for k in a[a.index("--json") + 1].split(",")}      # only what was asked for, as GitHub does
def gh(*a, **k):
    if a[:2] == ("pr", "view"): return 0, json.dumps(pick(PRS[int(a[2])], a))
    if a[:2] == ("pr", "list"): return 0, json.dumps([pick(p, a) for p in PRS.values()])
    if a[:2] == ("pr", "diff"): return 0, "".join(f"diff --git a/{f['path']} b/{f['path']}\n@@ -1 +1 @@\n+x\n" for f in PRS[int(a[2])]["files"])
    if a[:2] == ("issue", "view"): return 0, json.dumps(pick(ISSUES[int(a[2])], a))
    if a[:2] == ("issue", "list"): return 0, json.dumps([pick(i, a) for i in ISSUES.values()])
    return 1, "not faked: " + " ".join(map(str, a[:3]))
R.gh = gh
R._approver_files_read = lambda pr, log=None: ([{"path": f["path"], "previous": "", "status": "modified"} for f in PRS[int(pr)]["files"]], {f["path"]: "@@ -1 +1 @@\n-x = 1\n+x = 2\n" for f in PRS[int(pr)]["files"]}, "ok")
R.not_here = lambda: ""
M.auto_carry_live = lambda *a: False                # no git here; the carry of a head where only main moved: test_hold_forward.py
started = []; R.APPROVER_ASK = lambda pr, sha, *a, **k: started.append((pr, sha)) and False
def post(window, qn, tail="", gh=None, gates=(), **k):
    key = OQ.key_of(window, qn); QCS.append({"body": OQ.body(key, window, qn, gates=gates), "author": OWNER, "createdAt": "2026-12-29T10:00:00Z"})
    s = OQ._state(); s.setdefault("texts", {})[key] = {"text": qn}; OQ._save(s); return f"https://x/{len(QCS)}"
OQ.post, OQ.question_comments = post, lambda gh=None: list(QCS)
OQ.gate_read = lambda n, **k: (list(ICS.get(n, [])), list(QCS))
def answer(n, key, text, at="2026-12-29T11:00:00Z"): ICS.setdefault(n, []).append({"body": OQ.answer_body(key, text), "author": BOT, "createdAt": at})
def cards(pr, head): return [OQ.KEY_RE.search(c["body"])[1] for c in QCS if M.mark_of(c["body"]) == (pr, head)]
def sweep(): return R.merge_ok_sweep([dict(p) for p in PRS.values()], limit=None)
def reset():
    for d in (ISSUES, PRS, ICS): d.clear()
    QCS.clear(); started.clear(); OQ._save({})
    for f in (OQ.CHAT_STATE, OQ.STANDING_STATE): f.write_text("{}" if f == OQ.CHAT_STATE else "[]", encoding="utf-8")

# ---- 1) the case of PR 6499, and 4) his yes on the review question opens nothing ----
reset(); put(6499, 6493, labels=("blocked", "ready-for-human"))
post("review-6493", "QUESTION: האם למזג את PR #6499?\n1) מאשר מיזוג 2) לא עכשיו")
review_key = OQ.KEY_RE.search(QCS[0]["body"])[1]
answer(6493, review_key, M.OK, "2026-12-29T09:22:18Z")
assert R.merge_block(6499) != "" and R.MERGE_OK(6499, H1, [6493]) == "closed", "4: the review question is no merge gate"
assert sweep() == [6499] and len(cards(6499, H1)) == 1, "1: the merge card of this head is made, and his yes on the review question does not replace it"
card = QCS[-1]["body"]
assert OQ.gates_of(card) == [6493] and M.is_merge_ok(OQ._state()["texts"][cards(6499, H1)[0]]["text"])
text = OQ._state()["texts"][cards(6499, H1)[0]]["text"].split("\n")[0]
assert M.WHY_TASK in text and "PURPLE" not in text and "VERDICT" not in text, text
assert started == [], "no approver is asked: it cannot decide this one"
assert R.merge_block(6499) != "", "a card with no answer opens nothing"

# ---- 3) one question per head: an open card, a retire pass, an answer ----
assert sweep() == [] and len(cards(6499, H1)) == 1
qs = [{**q, "text": OQ._state()["texts"][q["key"]]["text"]} for q in OQ.open_questions(QCS) if q.get("mark")]
closed = []
assert M.retire_stale(qs, lambda pr, repo=None: ("OPEN", H1), lambda k, t: closed.append(t) or True, rejected=M.approver_rejected, rerouted=M.approver_working, not_owners=M.not_owners) == [], closed

# ---- 2) his yes opens this head only; the merge pass then merges it ----
answer(6493, cards(6499, H1)[0], M.OK)
assert R.MERGE_OK(6499, H1, [6493]) == "open" and R.merge_block(6499) == "", R.merge_block(6499)
assert R.pr_owner_gate(6493, 6499)[0] == "open"
assert sweep() == [] and len(cards(6499, H1)) == 1, "3: an answered head is not asked again"
merged, alarms = [], []
MG.tick(gh, lambda k: merged.append(k) or (0, "merged"), lambda *a, **k: alarms.append(a), Path(TMP) / "mergegap.json")
assert merged == ["6499"], (merged, alarms)
move(6499, H2)
assert R.MERGE_OK(6499, H2, [6493]) == "closed" and R.merge_block(6499) != "", "2: the yes was for the older head"
assert sweep() == [6499] and len(cards(6499, H2)) == 1 and len(cards(6499, H1)) == 1, "2: the new head has its own card"
assert R.merge_block(6499) != ""
answer(6493, cards(6499, H2)[0], M.LATER, "2026-12-29T12:00:00Z")
assert R.merge_block(6499) != "" and sweep() == [], "3: 'not now' is an answer too"

# ---- 1) whatever files, whatever review colour ----
reset(); put(70, 71, files=PLAIN_FILES, verdict="TEST: T0\nVERDICT: PASS")
assert R.merge_block(70) != "" and sweep() == [70] and len(cards(70, H1)) == 1, "plain files and a PASS: his card too"
# ... the lane's own merge step: the card, and a wait for the owner, no approver
reset(); put(72, 73, files=PLAIN_FILES, verdict="TEST: T0\nVERDICT: PASS")
R.read_checks, R.disable_auto = (lambda pr, log=None: [{"bucket": "pass"}]), (lambda *a, **k: None)
try: R.merge_ok_wait(72, H1); raise SystemExit("did not wait")
except R.MergeOkWaiting as e: assert e.owner and not e.model, vars(e)
assert len(cards(72, H1)) == 1 and started == []
# ... both halves: a task without the gate line is asked nothing more than today
for body in ("", "The merge waits for the reviewer.", "Out of scope: the owner's answer on the merge card."):
    reset(); put(74, 75, gate=body, verdict="TEST: T0\nVERDICT: PASS"); sweep()
    assert cards(74, H1) == [], body
reset(); put(76, 77, gate="", files=PLAIN_FILES); sweep(); assert QCS == [], "a PURPLE hold with no task gate is no merge card"
# ... the card does not depend on how the reviewer words the question, and it always shows that question, whole, with only the card's own two options
PERMISSION = "הרשאה חדשה נפתחת לכל סוכן, האם למזג למרות זאת?"
PLAIN = ["האם אתה מאשר למזג את PR #214?", "האם מאשרים למזג את PR #6?", "למזג את PR #6 עכשיו?", "Is it OK to merge PR #6?", "May PR #6 be merged?", "האם לאשר את המיזוג של PR #6?"]
MORE = [PERMISSION, "האם מאשרים למזג?", "האם למזג את שני הכפתורים למסך אחד?", "האם הכפתור יהיה כחול או אדום?", "האם למזג את PR #6 או לחכות?", "האם למזג את PR #6? נפתחת הרשאה חדשה.", "Merge PR #6 even though it opens a new permission?",
        "הרשאה חדשה. " * 20 + "למזג?"]
for q in PLAIN + MORE:
    for flag in (" hold", " merge-safe", ""):
        reset(); put(78, 79, files=PLAIN_FILES, verdict=f"TEST: T0\nVERDICT: PURPLE {q}{flag}")
        assert sweep() == [78] and len(cards(78, H1)) == 1, (q, flag)
        line = OQ._state()["texts"][cards(78, H1)[0]]["text"].split("\n")[0]
        assert q in line and M.GATE_ASKS in line, line
reset(); put(78, 79, verdict="TEST: T0\nVERDICT: PURPLE מה עדיף: 1) למזג 2) לחכות? hold"); sweep()
line = OQ._state()["texts"][cards(78, H1)[0]]["text"].split("\n")[0]; assert line.count("1)") == line.count("2)") == 1 and "1: למזג 2: לחכות" in line, line
# ... a game PR at T2: no card before the tester's PASS, then the card
for test, want in (("", []), ("TEST: PASS", [78]), ("TEST: FAIL the button is dead", [])):
    reset(); p = put(78, 79, files=["oren2/talents.js"], verdict=f"TEST: T2\nVERDICT: PURPLE {PERMISSION} hold")
    if test: p["comments"].append({"body": test, "createdAt": "2026-12-29T06:20:00Z", "author": OWNER})
    assert sweep() == want and len(cards(78, H1)) == len(want), test
reset(); put(80, 81, verdict="VERDICT: FIX tests missing"); sweep(); assert QCS == []

# ---- an unreadable task: no card and no 'not his', the next pass reads again ----
reset(); put(82, 83, files=PLAIN_FILES, verdict="VERDICT: PASS"); ISSUES.clear()
def no_issue(*a, **k): return (1, "HTTP 502") if a[0] == "issue" else gh(*a, **k)
R.gh = no_issue
assert M.card_allowed(82, H1, [83]) is None and M.not_owners(82, H1, [83]) is False and "cannot read" in R.merge_block(82)
R.gh = gh

# ---- 5) nothing stands in for his answer ----
reset(); put(6499, 6493); sweep()
real = R.APPROVER_OK, R.AUTO_OK, R._approved_for, R.REVIEW_OK
R.APPROVER_OK = R.AUTO_OK = R._approved_for = R.REVIEW_OK = lambda *a, **k: True
assert R.merge_block(6499) != "", "an approver approval is not his answer"
OQ.STANDING_STATE.write_text(json.dumps([{"issues": [n], "quote": "yes", "question": "may it merge?", "at": "2026-12-22T10:00:00Z", "until": "2099-01-01T00:00:00Z"} for n in (6493, 91, 93)]), encoding="utf-8")
assert R.MERGE_OK(6499, H1, [6493]) == "closed" and R.STANDING(6499, H1, [6493]) == "closed" and R.merge_block(6499) != "", "a standing approval is not his answer on this card"
M.TASK_STATE = lambda n: "open"      # ... nor before the card is up, on files a standing approval may open (the other half: the same PR with no task gate)
put(90, 91, files=PLAIN_FILES, verdict="VERDICT: PASS", gate=""); put(92, 93, files=PLAIN_FILES, verdict="VERDICT: PASS")
assert R.MERGE_OK(90, H1, [91]) == "open" and R.MERGE_OK(92, H1, [93]) == "closed"
answer(6493, cards(6499, H1)[0], M.OK); assert R.merge_block(6499) == ""
R.APPROVER_OK, R.AUTO_OK, R._approved_for, R.REVIEW_OK = real

# ---- 3) the reviewer's 'merge it?' of a gated task is not also asked as a review question: the merge card asks it ----
reset(); put(84, 85); asked = []; OQ.post = lambda w, q, *a, **k: asked.append((w, q)) or "u"
labels = []; R.set_labels, R.run_log_reason, R.tell_orchestrator = (lambda n, *a, **k: labels.append(n) or True), (lambda *a: None), (lambda *a, **k: None)
for q in [R.parse_verdict(PURPLE.split("\n")[1])[1]] + PLAIN: assert R.ask_owner(85, 84, q, "hold") is False and asked == [], (q, asked)
for i, q in enumerate(MORE, 1): assert R.ask_owner(85, 84, q, "hold") is False and len(asked) == i, f"more than 'merge it?' is asked on its own too: {q}"
assert labels == [], "a gated task does not park: its run goes on to the tester and the merge card"
put(86, 87, gate=""); asked.clear(); assert R.ask_owner(87, 86, "האם למזג את PR #86?", "hold") is True and len(asked) == 1 and labels == [87], "no task gate: asked and parked as before"
assert R.ask_owner(87, 86, "האם למזג את PR #86?", "merge-safe") is False and labels == [87]
R.gh = no_issue; assert R.ask_owner(85, 84, PLAIN[0], "hold") is True and len(asked) == 3, "an unreadable task: the question is asked, never dropped"; R.gh = gh
# ... and a run that ended before the merge card (a restart, a held tester) starts again at the tester / merge step; with no gate it stays the owner's
put(84, 85, files=["oren2/talents.js"], verdict=f"TEST: T2\nVERDICT: PURPLE {PLAIN[0]} hold"); put(86, 87, gate="", verdict=f"TEST: T2\nVERDICT: PURPLE {PLAIN[0]} hold")
assert R.resume_of(R.resume_info(85, PRS[84], []))[0] == "merge" and R.resume_of(R.resume_info(87, PRS[86], []))[0] == ""

# ---- the watchdog's label list (one shared issue list) carries the gate too ----
W._gh_read = lambda *a, **k: gh(*a)
assert M.TASK_GATE in W.open_issue_labels()[85] and M.TASK_GATE not in W.open_issue_labels()[87]
print("ok #6529 a task gate gets a merge card tied to its head")
