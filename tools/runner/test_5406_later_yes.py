"""#5406 the owner answered 'not now' on a merge card and later said yes in the chat for the same head: the yes is recorded on that card.
Fake gh / fake questions issue. Run: python3 tools/runner/test_5406_later_yes.py"""
import os, tempfile
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
import sys
from pathlib import Path
import trust
_login = trust.login
trust.login = lambda c: _login(c) or (("oren-study-bot" if "owner-answer" in (c.get("body") or "") or (c.get("body") or "").startswith("ANSWERED owner-q:") else "igalgerman") if isinstance(c, dict) else "")
sys.argv.append("--dry-run")
import runner as R, owner_q as OQ, merge_ok as M, qwin as QW

H, H2 = "a" * 40, "b" * 40
OQ.CHAT_STATE = Path(TMP) / "qwin_chat.json"
QW.CHAT_STATE = OQ.CHAT_STATE
QW.is_inspector = lambda *a: True
QW._chain = lambda: []
QW.live_terminals = lambda: []
QW.log = lambda m: None
live = {"head": H}
QW.pr_state = lambda pr, repo=None: ("OPEN", live["head"])
rejected = {"v": False}
M.approver_rejected = lambda pr, head, issues=None: rejected["v"]
M.auto_carry_live = lambda pr, head, qcs: False

cards, ics = [], []
OQ.question_comments = lambda gh=None: list(cards)
OQ.open_list = lambda gh=None: [q for q in OQ.open_questions(cards)]
OQ.gate_read = lambda n, **kw: (list(ics), list(cards))

def post(w, qn, tail="", gh=None, gates=(), **kw):
    key = OQ.key_of(w, qn)
    s = OQ._state(); s.setdefault("texts", {})[key] = {"text": qn, "en": ""}; OQ._save(s)
    cards.append({"body": OQ.body(key, w, qn, gates=gates), "author": {"login": "igalgerman"}})
    return f"card-{len(cards)}"

def ask(head=H):
    return M.ensure_item(7, [5], head, "t", "VERDICT: PASS", "o/r", post=post, live=lambda: ("OPEN", head), existing=lambda: list(cards), retire=lambda k, t: None)

def declined_card():
    """A card for head H that the owner answered 'not now' on the console (record on the issue, card closed)."""
    cards.clear(); ics.clear(); live["head"] = H; rejected["v"] = False
    OQ.CHAT_STATE.unlink(missing_ok=True); (R.RUNS / "qwin.json").unlink(missing_ok=True)
    s = OQ._state(); [s.pop(k, None) for k in ("merge_ok", "merge_carry", "merge_answers", "pending", "pending_answers")]; OQ._save(s)
    assert ask().startswith("card-")
    key = OQ.KEY_RE.search(cards[0]["body"])[1]
    ics.append({"body": OQ.answer_body(key, M.LATER), "author": {"login": "oren-study-bot"}, "createdAt": "2020-01-01T00:00:00Z"})
    cards.append({"body": f"ANSWERED owner-q:{key} {M.LATER}\n{OQ.MARK}", "author": {"login": "oren-study-bot"}})
    M.note_answer(7, H, M.LATER, key)
    return key

def gate(): return M.gate_state(7, H, [5])
def queued(): return OQ._state().get("pending_answers", [])

# not now with no later answer: gate closed, no new card
key = declined_card(); n = len(cards)
assert gate() == "closed" and ask() == "" and len(cards) == n and M.declined(7, H, [5]) is True

# not now -> later approve on the old card -> gate open, it is his latest answer, still no new card
rc, msg = QW.chat_answer(key, M.OK, "yes, merge it")
assert rc == 0, msg
assert gate() == "open", gate()
assert OQ.merge_state(5, list(ics), list(cards), OQ.local_chat()) == "open"
assert M.declined(7, H, [5]) is False and f"7:{H}" not in M.noted_refusals()
assert any(f"owner-answer:{key} via=inspector-chat" in p["text"] and p["n"] == 5 for p in queued()), queued()
assert ask() == "" and len(cards) == n
# only once: an approved card takes no further answer
rc, msg = QW.chat_answer(key, M.OK, "yes")
assert rc and "no open question" in msg, msg

# the inspector may name the PR instead of the old key (chat-answer and the one owner_answer function)
for call in (lambda: QW.chat_answer("7", M.OK, "approve 7"), lambda: QW.owner_answer("inspector", "#7", "approve", "approve 7")):
    declined_card(); rc, msg = call()
    assert rc == 0 and gate() == "open", msg

# refusals: nothing recorded, the gate stays closed
def refused(word, ref=None, text=M.OK, setup=lambda: None, call=None):
    k = declined_card(); setup()
    rc, msg = (call or (lambda r: QW.chat_answer(r, text, "his words")))(ref or k)
    assert rc and word in msg, (word, rc, msg)
    assert not queued() and gate() == "closed", (word, queued())

refused("already", text=M.LATER)
refused("moot", setup=lambda: live.update(head=H2))
refused("approver", setup=lambda: rejected.update(v=True))
refused("no open question", call=lambda k: QW._record(k, M.OK, "his words", "console"))       # only his chat answer
refused("no open question", ref="8")

# a card the owner never declined (retired by the runner) takes no late answer
k = declined_card(); ics.clear(); s = OQ._state(); s.pop("merge_answers"); OQ._save(s)
rc, msg = QW.chat_answer(k, M.OK, "yes")
assert rc and "no open question" in msg and not queued(), msg
print("OK")
