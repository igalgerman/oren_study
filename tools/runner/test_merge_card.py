"""#2869 owner console merge card tied to the exact PR head, answered from the phone.
Acceptance, each with its test below:
 1. the card says the PR in plain words, its test and review result and the short head id; one action (OK) that merges only that head
 2. the console shows 'received' at once, then 'merged' or 'refused' (the receipt posted to the console)
 3. the head changed after the card: the answer is refused (receipt) and a NEW card is sent for the new head
 4. only the owner's console login answers: an answer relayed by any other sender never counts
Fake console API (D1), fake PR state, the real merge_ok gate. Run: python3 tools/runner/test_merge_card.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import json, sys
sys.argv.append("--dry-run")
import runner as R, console_mirror as CM, owner_q as OQ, qwin as QW, merge_ok as M, scrub as SC
M.CARD_ALLOWED = lambda *a: True      # #5299: an owner-only change; which changes are the owner's: test_5299_no_merge_card.py

H1, H2 = "a" * 40, "b" * 40
REPO = "o/r"

# ---- 1) the card text: plain words, review result, tests, short head id, ONE merge action tied to the head ----
q = M.question(7, H1, "Tier R rule", "VERDICT: PASS", REPO)
first = q.split("\n")[0]
assert "PR #7" in first and "Tier R rule" in first and "PASS" in first, first
assert "בדיקות אוטומטיות: עברו" in first and f"גרסה {H1[:7]}" in first, first
assert QW.headline({"text": q})[1] == [M.OK, M.LATER], "the card has the one merge action and 'not now'"
assert f"merge-ok PR #7 head {H1}" in q, "the marker holds the full head: the OK counts for this head only"
assert CM.merge_ref(q) == (7, H1) and CM.merge_ref("שאלה רגילה? 1) כן 2) לא") is None
pl = CM.question_payload({"key": "kk", "text": q, "gates": [5], "at": "2030-01-01T00:00:00Z"}, "infra", REPO)
assert pl["merge"] == {"pr": 7, "head": H1} and M.OK in pl["options"], pl
assert "merge" not in CM.question_payload({"key": "k2", "text": "רגיל? 1) כן 2) לא"}, "infra"), "a plain question is no merge card"

# ---- pure rules: who may answer, which head, which receipt ----
assert M.card_refusal("console", ("OPEN", H1), H1) == "" and M.card_refusal("chat-card", ("OPEN", H1), H1) == ""
assert M.card_refusal("dot", ("OPEN", H1), H1) == M.WHY_RELAY and M.card_refusal("", ("OPEN", H1), H1) == M.WHY_RELAY and M.card_refusal(None, ("OPEN", H1), H1) == M.WHY_RELAY
assert M.card_refusal("console", ("OPEN", H2), H1) == M.WHY_MOVED, "head moved"
assert M.card_refusal("console", ("CLOSED", H1), H1) == M.WHY_CLOSED
assert M.card_refusal("console", None, H1) is None, "unreadable PR: decide nothing"
assert M.receipt_for(M.OK, ("MERGED", H1), H1) == ("merged", H1[:7])
assert M.receipt_for(M.OK, ("OPEN", H1), H1) is None, "still waiting for the runner's merge"
assert M.receipt_for(M.OK, ("OPEN", H2), H1) == ("refused", M.WHY_MOVED) and M.receipt_for(M.OK, ("CLOSED", H1), H1) == ("refused", M.WHY_CLOSED)
assert M.receipt_for(M.LATER, ("MERGED", H1), H1) is None, "'not now' has no receipt"

# ---- the console with fake D1, fake PR, fake qwin ----
class Net:
    def __init__(s): s.rows, s.calls, s.receipts = [], [], {}
    def http(s, method, url, key, body=None):
        p = url.split("/api/console/")[1].split("?")[0]; s.calls.append((method, p, key, body))
        if p == "questions" and method == "GET": return 200, {"questions": s.rows}
        if p == "merge-receipt": s.receipts[(body["repo"], body["key"])] = (body["state"], body["detail"]); return 200, {"ok": True}
        return 200, {}
net = Net(); CM.http = net.http
pr_state = {"v": ("OPEN", H1)}
CM.pr_now = lambda repo, n: pr_state["v"]
answers, closed = [], []
QW.answer = lambda key, text, via="", repo="", **k: answers.append((key, text, via)) or {}
OQ.mark_answered = lambda key, text="", gh=None: closed.append((key, text)) or True
import contextlib
OQ.in_repo = lambda repo: contextlib.nullcontext()
CONF = {"url": "https://c.test", "push_key": "pk", "read_key": "rk"}

def fresh(head=H1, key="card1"):
    """a card of `head` is open and was seen by the mirror; -> (state, opens, row)"""
    text = M.question(7, head, "Tier R rule", "VERDICT: PASS", REPO) + ""
    st = {}; CM.remember_cards(st, [{"key": key, "text": text}], REPO)
    assert st["mok"][f"{REPO}|{key}"] == {"pr": 7, "head": head, "prrepo": REPO}, st
    net.rows, net.calls, net.receipts = [], [], {}; answers.clear(); closed.clear(); pr_state["v"] = ("OPEN", head)
    return st, {REPO: {key}}, {"repo": REPO, "key": key, "answer": M.OK, "via": "console", "answered_at": 1}

# 2) accepted tap from the console: ONE record, then the receipt 'merged' when the runner merged that head
st, opens, row = fresh(); net.rows = [row]
assert CM.pull(opens, CONF, st) is False and answers == [("card1", M.OK, "console")], answers
assert not net.receipts, "right after the tap there is no 'merged' yet (the console shows 'received' from the tap itself)"
CM.pull(opens, CONF, st); assert len(answers) == 1, "the same tap is never recorded twice"
assert CM.receipts(CONF, st) is False and not net.receipts, "still open at the same head: waiting"
pr_state["v"] = ("MERGED", H1); assert CM.receipts(CONF, st) is False
assert net.receipts == {(REPO, "card1"): ("merged", H1[:7])}, net.receipts
net.receipts.clear(); CM.receipts(CONF, st); assert not net.receipts, "the receipt is posted once"
# the same through the chat card route
st, opens, row = fresh(); row["via"] = "chat-card"; net.rows = [row]; CM.pull(opens, CONF, st); assert answers == [("card1", M.OK, "chat-card")]

# 'not now' is received, never a merge and no receipt
st, opens, row = fresh(); row["answer"] = M.LATER; net.rows = [row]; CM.pull(opens, CONF, st)
assert answers == [("card1", M.LATER, "console")] and not st.get("receipts"), "no receipt for 'not now'"

# 3) the head changed after the card: refused with a receipt, no record, the card leaves the list
st, opens, row = fresh(); net.rows = [row]; pr_state["v"] = ("OPEN", H2)
assert CM.pull(opens, CONF, st) is False
assert answers == [] and net.receipts == {(REPO, "card1"): ("refused", M.WHY_MOVED)}, (answers, net.receipts)
assert closed == [("card1", M.CLOSED_BY_RUNNER)] and "card1" not in opens[REPO], "the old card is closed by the runner, never an owner answer"
# a tap that arrives after the runner closed the card locally (stale close ran first) is refused the same way
st, opens, row = fresh(); net.rows = [row]; opens[REPO].discard("card1"); pr_state["v"] = ("OPEN", H2)
CM.pull(opens, CONF, st); assert answers == [] and net.receipts[(REPO, "card1")] == ("refused", M.WHY_MOVED), "late tap on a closed stale card"
# the PR closed
st, opens, row = fresh(); net.rows = [row]; pr_state["v"] = ("CLOSED", H1); CM.pull(opens, CONF, st)
assert answers == [] and net.receipts[(REPO, "card1")] == ("refused", M.WHY_CLOSED)
# unreadable PR: nothing decided, retried next tick
st, opens, row = fresh(); net.rows = [row]; pr_state["v"] = None
assert CM.pull(opens, CONF, st) is True and answers == [] and not net.receipts and "card1" in opens[REPO]
pr_state["v"] = ("OPEN", H1); assert CM.pull(opens, CONF, st) is False and answers == [("card1", M.OK, "console")], "readable again: the tap counts"
# a receipt the console did not take is retried
st, opens, row = fresh(); net.rows = [row]; pr_state["v"] = ("OPEN", H2)
ok_http = net.http; CM.http = lambda m, u, k, b=None: (500, {}) if "merge-receipt" in u else ok_http(m, u, k, b)
assert CM.pull(opens, CONF, st) is True and answers == [] and "card1" in opens[REPO], "receipt not taken: nothing settled, retry"
CM.http = ok_http; assert CM.pull(opens, CONF, st) is False and net.receipts[(REPO, "card1")] == ("refused", M.WHY_MOVED)

# 4) only the owner's console login: a relayed answer never counts, whatever its words
for via in ("dot", "relay", "chat", "inspector", "", None, "console "):
    st, opens, row = fresh(); row["via"] = via; net.rows = [row]; CM.pull(opens, CONF, st)
    assert answers == [] and net.receipts[(REPO, "card1")] == ("refused", M.WHY_RELAY), (via, answers, net.receipts)
    assert closed == [("card1", M.CLOSED_BY_RUNNER)], "the relayed answer does not stay as the card's answer"
# a plain (non merge) question is relayed too; #5709 only when it came from his console
text = "Zorvak רוצה? 1) כן 2) לא"; st = {}; net.rows, answers[:] = [{"repo": REPO, "key": "plain", "answer": "כן", "via": "weird", "answered_at": 1}], []
CM.pull({REPO: {"plain"}}, CONF, st); assert answers == [], answers
net.rows[0].update(via="console", answered_at=2); CM.pull({REPO: {"plain"}}, CONF, st); assert answers == [("plain", "כן", "console")], answers

# 3b/4b) the real gate: the stale tap never opens the gate of the new head, and the new head gets its own NEW card
k1 = OQ.key_of("#5", M.question(7, H1, "t", "PASS", REPO)); qc1 = {"body": OQ.body(k1, "#5", M.question(7, H1, "t", "PASS", REPO), gates=(5,)), "author": {"login": "igalgerman"}}
rec = {"body": OQ.answer_body(k1, M.OK), "author": {"login": "oren-study-bot"}, "createdAt": "2030-01-01T00:00:00Z"}
import trust
_login = trust.login
trust.login = lambda c: _login(c) or (("oren-study-bot" if "owner-answer:" in (c.get("body") or "") else "igalgerman") if isinstance(c, dict) else "")
assert M.gate_open(7, H1, [5], {5: [rec]}, [qc1], OQ.gate), "the owner's tap opens the gate of H1"
assert not M.gate_open(7, H2, [5], {5: [rec]}, [qc1], OQ.gate), "...and not of the moved head H2: it needs its own tap"
posts = []
OQ.question_comments = lambda *a, **k: [qc1]
r = M.ensure_item(7, [5], H2, "t", "VERDICT: PASS", REPO, post=lambda w, text, gates=(), **kw: posts.append(text) or "url", live=lambda: ("OPEN", H2), why="")
assert r == "url" and len(posts) == 1 and f"head {H2}" in posts[0] and f"גרסה {H2[:7]}" in posts[0], "a new card for the new head, with its own short id"

# ---- #3035 the chat card of an open merge card carries the console link of exactly that card (built at run time from the console config) ----
pl = CM.question_payload({"key": "kk", "text": q, "at": "2030-01-01T00:00:00Z"}, "infra", REPO, base="https://c.test/")
assert pl["merge"]["link"] == "https://c.test/console#kk" and "console#" not in pl["text_he"], pl
assert pl["text_he"] == CM.question_payload({"key": "kk", "text": q}, "infra", REPO)["text_he"], "the Hebrew text is unchanged"
assert "link" not in CM.question_payload({"key": "kk", "text": q}, "infra", REPO)["merge"], "no console address without the local config"
assert "merge" not in CM.question_payload({"key": "k2", "text": "רגיל? 1) כן 2) לא"}, "infra", REPO, base="https://c.test"), "a plain question has no card link"
assert "pk" not in pl["merge"]["link"].split("console#")[1] and "?" not in pl["merge"]["link"], "the link holds the card id only: no key, no token"
assert pl["merge"] == {"pr": 7, "head": H1, "link": "https://c.test/console#kk"} and pl["options"] == [M.OK, M.LATER], "the chat shows the PR and the link; the decision and the options are unchanged"
assert "https://c.test" not in open(CM.__file__, encoding="utf-8").read(), "no console address in the code"
assert "console#" in open(CM.__file__, encoding="utf-8").read()
# push() sends the link built from the config url
net.rows, net.calls = [], []
CM.push([{"key": "kk", "text": q, "at": "2030-01-01T00:00:00Z"}], CONF, {}, "infra", 0, REPO)
sent = [c[3] for c in net.calls if c[1] == "question"]
assert sent and sent[0]["merge"]["link"] == "https://c.test/console#kk", sent
print("ok #2869 merge card: text, receipt, stale head refused, console login only")
