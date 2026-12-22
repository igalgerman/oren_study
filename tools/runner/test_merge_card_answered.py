"""#3935 a head the owner already answered (yes, no or 'not now') never gets another merge card until the head changes.
Acceptance, each with its test below:
 1. (#4625, read from the runner/owner_q logs 18 Dec: the 12-14 Dec re-posts came from merge_ok.escalate_head via mergegap.tier_r_step, by elimination (ensure_item refused those heads, reissue had no open card); section 2 below replays exactly that case: answered head, no open card)
 2. a head with a recorded answer gets no new card, also after the approver-rejected escalation (the tests fail without the fix)
 3. a duplicate card that is already open is retired with no answer recorded for the owner
 4. a head answered 'not now' gets no 'card still open' push or alarm until the head changes
Fake gh / fake questions issue. Run: python3 tools/runner/test_merge_card_answered.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import sys
from pathlib import Path
import trust
_login = trust.login
trust.login = lambda c: _login(c) or (("oren-study-bot" if "owner-answer:" in (c.get("body") or "") or (c.get("body") or "").startswith("ANSWERED owner-q:") else "igalgerman") if isinstance(c, dict) else "")
sys.argv.append("--dry-run")
import runner as R, owner_q as OQ, merge_ok as M, card_push as CP, console_mirror as CM
M.card_allowed = lambda *a, **k: True      # #5299: these cases are a money / key PR (the only kind that still gets a card; test_5299_no_merge_card.py)

H1, H2 = "a" * 40, "b" * 40
REPO = "o/r"
OQ.CHAT_STATE = Path(TMP) / "qwin_chat.json"

def reset():
    s = OQ._state(); s["pending"] = []; [s.pop(k, None) for k in ("merge_ok", "merge_carry", "merge_answers")]; OQ._save(s)

class Issue:
    """A fake questions issue (post / mark_answered / open_list / question_comments over one list of comments)."""
    def __init__(self): self.cs = []; self.texts = {}
    def post(self, w, qn, tail="", gh=None, gates=(), **kw):
        key = OQ.key_of(w, qn); self.texts[key] = qn; self.cs.append({"body": OQ.body(key, w, qn, gates=gates), "author": {"login": "igalgerman"}}); return f"card-{len(self.cs)}"
    def mark(self, key, text="", gh=None):
        self.cs.append({"body": f"ANSWERED owner-q:{key} {text}\n{OQ.MARK}", "author": {"login": "oren-study-bot"}}); return True
    def open(self, gh=None): return [{**q, "text": self.texts.get(q["key"], q["text"])} for q in OQ.open_questions(self.cs)]
    def comments(self, gh=None): return list(self.cs)

def install(iss):
    sv = (OQ.post, OQ.mark_answered, OQ.open_list, OQ.question_comments)
    OQ.post, OQ.mark_answered, OQ.open_list, OQ.question_comments = iss.post, iss.mark, iss.open, iss.comments
    return sv
def restore(sv): OQ.post, OQ.mark_answered, OQ.open_list, OQ.question_comments = sv

def ask(iss, head, **k):
    return M.ensure_item(7, [5], head, "t", "VERDICT: PASS", REPO, post=iss.post, live=lambda: ("OPEN", head), existing=iss.comments, retire=lambda key, t: iss.mark(key, t), **k)
def rec(key, text): return {"body": OQ.answer_body(key, text), "author": {"login": "oren-study-bot"}, "createdAt": "2030-01-01T00:00:00Z"}
def merge_cards(iss): return [q for q in iss.open() if M.is_merge_ok(q["text"])]
def no_owner_answer(iss): return not any("owner-answer:" in (c.get("body") or "") for c in iss.cs)

# ---- 2) a console answer noted after the runner retired the card: the head is not re-asked ----
reset(); iss = Issue(); assert ask(iss, H1).startswith("card-")
key = merge_cards(iss)[0]["key"]
iss.mark(key, "retired: rerouted to the Opus approver (#3295)")                  # the runner retired the card (off the owner's list)
assert ask(iss, H1, answered=lambda: False).startswith("card-"), "no answer known yet: a retired card is re-asked (#4004, as before)"
reset(); iss = Issue(); ask(iss, H1); key = merge_cards(iss)[0]["key"]
iss.mark(key, "retired: rerouted to the Opus approver (#3295)")
M.note_answer(7, H1, M.LATER, key)                                               # the console answer (D1) reaches the runner: 'not now' for this head
assert ask(iss, H1) == "" and len(merge_cards(iss)) == 0, "a head with a recorded answer is never asked again"
assert ask(iss, H2).startswith("card-"), "a new head is a new question"
assert M.declined(7, H1, [5], read=lambda n: ([], iss.cs)) is True, "the merge-gap watchdog reads the noted 'not now' too (no card, no alarm)"
assert M.declined(7, H2, [5], read=lambda n: ([], iss.cs)) is False

# a yes and a no are recorded answers too; only a changed head asks again
for ans in (M.OK, "לא"):
    reset(); iss = Issue(); ask(iss, H1); key = merge_cards(iss)[0]["key"]; iss.mark(key, "retired: PR #7 has a new head")
    M.note_answer(7, H1, ans, key)
    assert ask(iss, H1) == "", ans

# ---- 2) after the approver-rejected escalation: the answered head gets neither the escalation card nor a reissue ----
reset(); iss = Issue(); sv = install(iss)
try:
    ask(iss, H1); key = merge_cards(iss)[0]["key"]
    ics = [rec(key, M.LATER)]                                                    # the owner's 'not now' as a GitHub answer record, the card is closed by the relay
    iss.mark(key, "owner answer relayed")
    rd = lambda n: (ics, iss.cs)
    assert M.answered_head(7, H1, [5], read=rd) is True, "a GitHub answer record on a card of this head"
    assert M.answered_head(7, H2, [5], read=rd) is False, "a new head is a new question"
    assert M.answered_head(7, H1, [5], read=lambda n: (None, None)) is None, "unreadable: decide nothing"
    assert M.escalate_head(7, [5], H1, "t", "VERDICT: PASS", REPO, live=lambda: ("OPEN", H1), answered=lambda: M.answered_head(7, H1, [5], read=rd)) == "" and not merge_cards(iss), "no escalation card for an answered head"
    assert M.escalate_head(7, [5], H1, "t", "VERDICT: PASS", REPO, live=lambda: ("OPEN", H1), answered=lambda: None) is None, "unreadable answers: nothing posted, retried"
    assert M.escalate_head(7, [5], H1, "t", "VERDICT: PASS", REPO, live=lambda: ("OPEN", H1), answered=lambda: False).startswith("card-"), "no answer: the escalation card is posted as before"
    r, err = M.reissue(merge_cards(iss)[0]["key"], 7, H1, "t", "VERDICT: PASS", REPO, live=lambda: ("OPEN", H1), why=M.WHY_REJECTED, issues=[5], rejected=lambda: True, answered=lambda: True)
    assert r is None and "answered" in err, (r, err)
finally: restore(sv)

# (b) a card queued while GitHub was limited is posted after the owner answered its head: it is dropped, never posted
reset(); iss = Issue(); sv = install(iss)
try:
    qtext = M.question(7, H1, "t", "VERDICT: PASS", REPO, "why")
    s_ = OQ._state(); s_["pending"] = [{"window": "#5", "question": qtext, "tail": "", "gates": [5], "he": None, "tries": 1}]; OQ._save(s_)
    sent = []; keep = (OQ.post, OQ._issue_closed, M.pr_live, M.answered_head)
    OQ.post = lambda *a, **k: sent.append(a) or "card"; OQ._issue_closed = lambda n, gh=None: False; M.pr_live = lambda pr, repo=None: ("OPEN", H1)
    M.answered_head = lambda pr, head, issues, read=None, skip="": None
    OQ._flush_one(); assert not sent and OQ._state()["pending"], "unreadable answers: the card stays queued, nothing is posted"
    M.answered_head = keep[3]; M.note_answer(7, H1, M.LATER, "e" * 12)
    OQ._flush_one(); assert not sent and not OQ._state()["pending"], (sent, OQ._state()["pending"])
    s_ = OQ._state(); s_["pending"] = [{"window": "#5", "question": M.question(7, H2, "t", "VERDICT: PASS", REPO, "why"), "tail": "", "gates": [5], "he": None, "tries": 1}]; OQ._save(s_)
    M.pr_live = lambda pr, repo=None: ("OPEN", H2); M.answered_head = lambda pr, head, issues, read=None, skip="": False; OQ._flush_one(); assert len(sent) == 1, "a new head's queued card is posted as before"
finally: OQ.post, OQ._issue_closed, M.pr_live, M.answered_head = keep; restore(sv)
# one record of an answer: a re-answered head moves to the end, so the cap (200) never drops it first
reset(); M.note_answer(1, H1, M.LATER, "k")
for i in range(2, 201): M.note_answer(i, H1, M.LATER, "k")
M.note_answer(1, H1, M.LATER, "k")
for i in range(201, 206): M.note_answer(i, H1, M.LATER, "k")
assert f"1:{H1}" in M.noted_refusals() and f"2:{H1}" not in M.noted_refusals() and len(M.noted_refusals()) == 200
# noted_refusals never raises (an unreadable record suppresses nothing)
_st = OQ._state; OQ._state = lambda: 1 / 0
try: assert M.noted_refusals() == set()
finally: OQ._state = _st

# ---- 3) a duplicate card that is already open is retired: ANSWERED line only, no owner answer ----
reset(); iss = Issue(); ask(iss, H1); k1 = merge_cards(iss)[0]["key"]
iss.mark(k1, "owner answer relayed")                                             # the first card is answered 'not now' (record below)
dup = M.question(7, H1, "t", "VERDICT: PASS", REPO, "why") + "\n(duplicate)"
iss.post("#5", dup, gates=(5,)); k2 = [q for q in merge_cards(iss)][0]["key"]; assert k2 != k1
ics = [rec(k1, M.LATER)]
got = M.retire_duplicates(iss.open(), lambda k, t="": iss.mark(k, t), answered=lambda pr, head, issues, skip: M.answered_head(pr, head, issues, read=lambda n: (ics, iss.cs), skip=skip))
assert got == [k2] and not merge_cards(iss), got
assert no_owner_answer(iss), "the retirement writes no owner answer"
assert M.closed_stale([c for c in iss.cs if k2 in c["body"] and not c["body"].startswith("ANSWERED")][0], iss.cs), "it reads as retired by the runner, never as an owner answer"
assert M.retire_duplicates(iss.open(), lambda k, t="": iss.mark(k, t), answered=lambda *a: False) == [], "nothing open: nothing to do"
# two open cards for the same head, neither answered: the oldest stays
reset(); iss = Issue(); ask(iss, H1); iss.post("#5", dup, gates=(5,))
a, b = [q["key"] for q in merge_cards(iss)]
assert M.retire_duplicates(iss.open(), lambda k, t="": iss.mark(k, t), answered=lambda *a: False) == [b] and [q["key"] for q in merge_cards(iss)] == [a]
# a card of ANOTHER head is not a duplicate; the card the noted answer belongs to is not retired
reset(); iss = Issue(); iss.post("#5", M.question(7, H1, "t", "VERDICT: PASS", REPO, "why"), gates=(5,)); iss.post("#5", M.question(7, H2, "t", "VERDICT: PASS", REPO, "why"), gates=(5,))
assert len(merge_cards(iss)) == 2, "two open cards, two heads"
assert M.retire_duplicates(iss.open(), lambda k, t="": iss.mark(k, t), answered=lambda *a: False) == [] and len(merge_cards(iss)) == 2, "a card of ANOTHER head is not a duplicate"
reset(); iss = Issue(); ask(iss, H1); k = merge_cards(iss)[0]["key"]; M.note_answer(7, H1, M.LATER, k)
assert M.retire_duplicates(iss.open(), lambda k_, t="": iss.mark(k_, t), answered=lambda *a: False) == [], "the answered card itself (its relay is pending) is no duplicate"
M.note_answer(7, H1, M.LATER, "f" * 12)
assert M.retire_duplicates(iss.open(), lambda k_, t="": iss.mark(k_, t), answered=lambda *a: False) == [k], "an open card of an answered head (another key answered) is retired"

# ---- 4) 'card still open' push and alarm: none for a head answered 'not now'; a new head rings as today ----
reset(); iss = Issue(); ask(iss, H1); card1 = merge_cards(iss)[0]
NOW = 1_800_000_000
sent, alarms = [], []
notify = lambda t: sent.append(t) or True; alarm = lambda r, s, t: alarms.append((r, s, t))
st = {}
CP.tick([card1], st, NOW, notify, alarm); CP.tick([card1], st, NOW + 1800, notify, alarm)
assert len(sent) == 1 and len(alarms) == 1, "before any answer a card still open rings as before"
reset(); st.clear(); sent.clear(); alarms.clear()
M.note_answer(7, H1, M.LATER, "e" * 12)      # console_mirror.merge_card_answer and qwin chat_answer (test_qwin.py) both call this
def shown_cards(cards): bad = CM.unlisted(cards, CM.declined_set({})); return [q for q in cards if q["key"] not in bad]      # what console_mirror.tick hands to card_push.tick
assert shown_cards([card1]) == []
for dt in (0, 1800, 7200): CP.tick(shown_cards([card1]), st, NOW + dt, notify, alarm)
assert not sent and not alarms, (sent, alarms)
iss2 = Issue(); ask(iss2, H2); card2 = merge_cards(iss2)[0]
CP.tick(shown_cards([card2]), st, NOW, notify, alarm); CP.tick(shown_cards([card2]), st, NOW + 1800, notify, alarm)
assert len(sent) == 1 and len(alarms) == 1, "the head changed: its card rings as today"
# ---- 5) #4546: the carry chain stops at a declined head (runner mech-update carry, old map entries) ----
reset(); iss = Issue(); ask(iss, H1); k = merge_cards(iss)[0]["key"]; M.note_answer(7, H1, M.LATER, k)
M.carry(7, H1, H2)
assert M.chain(7, H2, M.carry_map()) == [H2], "a declined head is not part of the chain of a carried head"
assert M.noted(7, H2) is None
assert ask(iss, H2).startswith("card-") and any(H2 in q["text"] for q in merge_cards(iss)), "declined old card + carry: the new head still gets one card"
reset(); iss = Issue(); ask(iss, H1); k = merge_cards(iss)[0]["key"]; M.note_answer(7, H1, "מאשר מיזוג", k); M.carry(7, H1, H2)
assert M.chain(7, H2, M.carry_map()) == [H2, H1], "a yes card still carries"
print("OK")
