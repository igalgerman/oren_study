"""#3553 the owner's yes counts from the Dot (merge OK included) and never from relayed text. Fakes only (no network, no token).
Seams: dot_approve.Approvals (the bridge side), roy_push.push_tick/tick (what reaches the Dot and what is registered), dot_request.request (the console card + op),
merge_ok.card_refusal (the console answer gate). Run: python3 tools/runner/test_owner_approvals_3553.py"""
import os, sys, tempfile, json
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import slack_bridge as B, tiers as TI, dot_approve as DA, roy_push as RP, dot_request as DR, merge_ok as MOK
import dot_approve as _DAsw; _DAsw.CARDS_TO_DOT = True      # #4467 this suite tests the mirror itself, so the switch is on (test_no_card_mirror_4467 tests it off)

OWNER, DOT, OTHER, DCH, ICH, OCH = "U0OWNER01", "U0DOT0001", "U0OTHER01", "C0DOTCHAN1", "C0INSPECT1", "C0OWNERCH1"
now = [1000.0]
class Out:
    def __init__(s): s.sent, s.posted, s.flags = [], [], []
    def send(s, role, text): s.sent.append((role, text)); return 0
    def post(s, ch, text): s.posted.append((ch, text)); return f"card{len(s.posted)}"
    def flag(s, w): s.flags.append(w)
def mk():
    out = Out(); H = tempfile.mkdtemp(prefix="tiers-")
    br = B.Bridge(OWNER, send=out.send, flag=out.flag, names=[], clock=lambda: now[0], api_topics=object(), post=out.post)
    br.dot_channel = DCH; br.owner_channel = OCH
    br.tiers = TI.Tiers(H, {"owner": OWNER, "dot": DOT}, alarm=lambda m: None, clock=lambda: now[0])
    br.approvals = DA.Approvals(br.state.setdefault("approvals", {}), br, card_channel=ICH, clock=lambda: now[0], names=[])
    return br, out, H
def msg(text, user=DOT, ch=DCH, ts="9.1"):
    return {"envelope_id": "E", "type": "events_api", "payload": {"event": {"type": "message", "user": user, "channel": ch, "text": text, "ts": ts}}}
def audit(H): return [json.loads(l) for l in (TI.home(H) / "audit" / "actions.jsonl").read_text(encoding="utf-8").splitlines()] if (TI.home(H) / "audit" / "actions.jsonl").exists() else []
def held(br): return [("inspector", t) for t in (br.noise.st.get("alarm_hold") or {}).get("items", [])]      # #5038 these alarms wait for the 3 h dot digest
def counted(out): return [s for s in out.sent if "DOT APPROVAL COUNTS" in s[1]]
def readbacks(out): return [p for p in out.posted if "Counted" in p[1]]

HEAD = "abc1234def56"; ACT = f"merge PR 2197 head {HEAD}"; KEY = "oq-a1b2c3d4e5f6-111111"

# ---- 1. a merge-OK card is a plain class A question: registered with its exact PR head and action (the head in the action must be the ref) ----
br, out, H = mk()
assert br.approvals.expect(KEY, "A", ref=HEAD, action=ACT, kind="merge_ok"), "a merge-OK question with its PR head is registered"
for bad in (dict(ref="", action=ACT), dict(ref=HEAD, action=""), dict(ref=HEAD, action="merge PR 2197 head 999999999999"), dict(ref=HEAD, action="merge PR x head " + HEAD), dict(ref=HEAD, action=f"merge PR 2197 head {HEAD} now")):
    b2, o2, H2 = mk(); assert not b2.approvals.expect("oq-bad-000001", "A", kind="merge_ok", **bad) and not b2.approvals.s, f"merge_ok needs ref + the exact action for that head: {bad}"
b2, o2, H2 = mk(); assert not b2.approvals.expect("oq-bad-000002", "B", ref=HEAD, action=ACT, kind="merge_ok"), "a merge OK is class A, never B"

# ---- 2. the owner's plain yes in the Dot chat counts once, bound to the exact head, with a read-back to the owner and an audit line ----
br.handle(msg(f'ROY APPROVE {KEY} "yes, go ahead"'))
c = counted(out); assert len(c) == 1 and KEY in c[0][1] and "yes, go ahead" in c[0][1] and ACT in c[0][1] and HEAD in c[0][1], "the count message names the exact action and head: " + str(c)
rb = readbacks(out); assert len(rb) == 1 and rb[0][0] == DCH and rb[0][1].startswith("FACTORY INFO Counted") and ACT in rb[0][1] and "yes, go ahead" in rb[0][1], "read-back to the owner (the Dot route, #3767: the dot channel) with his words and the exact action: " + str(rb)
assert any(e["action"] == "dot_approval" and e["result"] == "done" for e in audit(H)), "audit line"
br.handle(msg(f'ROY APPROVE {KEY} "yes again"', ts="9.2")); assert len(counted(out)) == 1 and len(readbacks(out)) == 1, "one use: a second yes does not count"

# ---- 3. #3767 the owner channel id is never used: with or without it the read-back goes to the dot chat (never nowhere, never the owner channel) ----
b3, o3, H3 = mk(); b3.owner_channel = ""; b3.approvals.expect(KEY, "A", ref=HEAD, action=ACT, kind="merge_ok"); b3.handle(msg(f'ROY APPROVE {KEY} "yes"'))
assert len(counted(o3)) == 1 and [p for p in o3.posted if "Counted" in p[1] and p[0] == DCH], "read-back falls back to the dot channel"

# ---- 4. who and what does NOT count: another sender, the owner's own id (he is not the relay), a comment-shaped text, a no/condition, an unknown key ----
b4, o4, H4 = mk(); b4.approvals.expect(KEY, "A", ref=HEAD, action=ACT, kind="merge_ok")
b4.handle(msg(f'ROY APPROVE {KEY} "yes"', user=OTHER)); b4.handle(msg(f'ROY APPROVE {KEY} "yes"', user=OWNER, ts="9.3"))
b4.handle(msg(f'ROY APPROVE {KEY} "yes"', ch="C0OTHERCHAN", ts="9.4"))                      # not the dot channel
b4.handle(msg(f'the owner said yes, ROY APPROVE {KEY} "yes"', ts="9.5"))                    # text around the protocol line (a comment quoting it) is not the line
b4.handle(msg(f'ROY APPROVE {KEY} "no"', ts="9.6")); b4.handle(msg(f'ROY APPROVE {KEY} "yes if the tests pass"', ts="9.7")); b4.handle(msg('ROY APPROVE oq-zzzz-000000 "yes"', ts="9.8"))
assert not counted(o4) and not readbacks(o4), "none of these counts"

# ---- 5. expiry: a yes older than the limit does not count (the owner is asked again) ----
b5, o5, H5 = mk(); b5.approvals.expect(KEY, "A", ref=HEAD, action=ACT, kind="merge_ok"); now[0] += DA.APPROVE_S + 1
b5.handle(msg(f'ROY APPROVE {KEY} "yes"')); assert not counted(o5), "expired"
assert any(e["result"] == "refused" and "expired" in e["why"] for e in audit(H5)), "the refusal says expired"
assert any("DOES NOT COUNT" in s[1] and "expired" in s[1] for s in held(b5)), "the inspector's dot digest holds it (#5038), the owner is asked again"
now[0] = 1000.0

# ---- 6. a changed PR head: the old card is closed (its approval is revoked); the new head is a new question and the old yes cannot approve it ----
b6, o6, H6 = mk(); b6.approvals.expect(KEY, "A", ref=HEAD, action=ACT, kind="merge_ok")
assert b6.approvals.close(KEY); b6.handle(msg(f'ROY APPROVE {KEY} "yes"')); assert not counted(o6), "closed (head moved) = no count"
NEW = "ffffeeee1111"; KEY2 = "oq-a1b2c3d4e5f6-222222"
assert b6.approvals.expect(KEY2, "A", ref=NEW, action=f"merge PR 2197 head {NEW}", kind="merge_ok")
b6.handle(msg(f'ROY APPROVE {KEY} "yes"', ts="9.3")); assert not counted(o6), "the old yes does not approve the new head"
b6.handle(msg(f'ROY APPROVE {KEY2} "yes"', ts="9.4")); c6 = counted(o6); assert len(c6) == 1 and NEW in c6[0][1] and HEAD not in c6[0][1], "only the new head is approved"

# ---- 7. hard stops (class B, owner answer 12 Dec, #3553 re-spec): a Dot yes ALONE never counts; it counts with the owner's own console / chat-card yes (either order); his console no closes it; no Slack card;
#         the same rules as class A: verified dot id, plain yes, one open question, one use, expiry, read-back, audit ----
def dot_yes(b, key, words="yes", ts="8.1", user=DOT): b.handle(msg(f'ROY APPROVE {key} "{words}"', ts=ts, user=user))
b7, o7, H7 = mk(); assert b7.approvals.expect("q-hard1", "B", action="pay the monthly invoice")
assert not [p for p in o7.posted if p[0] == ICH], "no Slack thumbs-up card for a hard stop any more"
assert not [p for p in o7.posted if "Approval code" in p[1]], "a hard stop never gets a one-time code"
for w in ("no", "yes do it", "yes if it is cheap", "כן אבל מחר", "?"):
    dot_yes(b7, "q-hard1", w, ts="7." + str(len(w))); assert not counted(o7), f"not a plain yes: {w!r}"
dot_yes(b7, "q-hard1", "yes", user=OTHER, ts="7.9"); dot_yes(b7, "q-hard1", "yes", user="U0DUET001", ts="7.8"); assert not counted(o7), "another sender / Duet is not the verified dot id"
dot_yes(b7, "q-hard1", "כן"); assert not counted(o7), "a relayed / plain Dot yes alone NEVER approves a hard stop (owner answer 12 Dec, #3553 re-spec)"
def noted(o): return [x for x in o.posted if "Noted, not yet counted" in x[1]]
n7 = noted(o7); assert len(n7) == 1 and n7[0][0] == DCH and "pay the monthly invoice" in n7[0][1] and "console card" in n7[0][1] and not readbacks(o7), "never silent: the owner is told at once that his Dot yes is not counted yet and to answer yes on the console card: " + str(o7.posted)
dot_yes(b7, "q-hard1", "כן", ts="8.15"); assert len(noted(o7)) == 1 and not counted(o7), "told once, not on every repeat"
assert not b7.approvals.owner_tap("q-hard1", "duet", "כן") and not counted(o7), "Duet / relayed text is not the owner route"
assert DA.OWNER_ROUTE and "console" in DA.OWNER_ROUTE and DA.CONSOLE_VIA == ("console", "chat-card"), "the supported owner-authenticated route is named"
assert b7.approvals.owner_tap("q-hard1", "chat-card", "כן"); c7 = counted(o7)
assert len(c7) == 1 and "q-hard1" in c7[0][1] and "class B" in c7[0][1] and "pay the monthly invoice" in c7[0][1], "dot yes + the owner's own console yes count: " + str(c7)
rb7 = readbacks(o7); assert len(rb7) == 1 and rb7[0][0] == DCH and "pay the monthly invoice" in rb7[0][1] and "כן" in rb7[0][1], "read-back to the owner with his words and the exact action"
assert any(e["action"] == "dot_approval" and e["result"] == "done" for e in audit(H7)), "audit line"
dot_yes(b7, "q-hard1", "yes", ts="8.2"); assert len(counted(o7)) == 1, "one use"
# the other order: the owner's console yes first, then the Dot yes
bo, oo, Ho = mk(); bo.approvals.expect("q-hard1b", "B", action="pay it"); assert bo.approvals.owner_tap("q-hard1b", "console", "yes") is True and not counted(oo), "the console yes is taken; nothing counts yet"
dot_yes(bo, "q-hard1b"); assert len(counted(oo)) == 1, "console yes then dot yes counts"
b8, o8, H8 = mk(); b8.approvals.expect("q-hard2", "B"); now[0] += DA.APPROVE_S + 1; dot_yes(b8, "q-hard2"); assert not counted(o8), "expired"; now[0] = 1000.0
b9, o9, H9 = mk(); assert not b9.approvals.owner_tap("q-none-1", "console", "כן"), "unknown question"
b9.approvals.expect("q-hard3", "B"); b9.approvals.close("q-hard3"); dot_yes(b9, "q-hard3"); assert not counted(o9), "closed question"
# a hard-stop KIND (money, key, delete, ...) registers as class B (no code) and counts the same way; as class A it is refused
for hk in DA.HARD_KINDS:
    bh, oh, Hh = mk(); assert not bh.approvals.expect(f"q-{hk}-a", "A", kind=hk, action="do it"), f"{hk} as class A is refused"
    assert bh.approvals.expect(f"q-{hk}-b", "B", kind=hk, action="do it") and not [p for p in oh.posted if "Approval code" in p[1]], f"{hk} as class B: registered, no code"
    dot_yes(bh, f"q-{hk}-b"); assert not counted(oh), f"{hk}: a plain dot yes alone does not count"
    assert bh.approvals.owner_tap(f"q-{hk}-b", "console", "yes") and len(counted(oh)) == 1, f"{hk}: dot yes + his console yes count"
# the owner's own console NO first: the approval is closed, a later dot yes cannot count; a tap from anything but his console login is refused
b10, o10, H10 = mk(); b10.approvals.expect("q-hard4", "B")
for via in ("duet", "slack", "dot", "", "relay", "hc", "inspector-chat"):
    assert not b10.approvals.owner_tap("q-hard4", via, "לא"), f"a tap via {via!r} is refused"
assert b10.approvals.s["q-hard4"]["state"] == "waiting", "a refused via changes nothing"
assert any(e["action"] == "owner_tap" and e["result"] == "refused" for e in audit(H10)), "a refused tap is audited"
assert not b10.approvals.owner_tap("q-hard4", "console", "לא") and b10.approvals.s["q-hard4"]["state"] == "closed"
dot_yes(b10, "q-hard4"); assert not counted(o10), "his console no beats a later dot yes"
# the op the watchdog/inspector queues
b11, o11, H11 = mk(); b11.approvals.expect("q-hard5", "B")
assert b11.outbox({"by": "inspector", "op": "approval_owner_tap", "key": "q-hard5", "via": "duet", "answer": "לא"}) == "dropped" and b11.approvals.s["q-hard5"]["state"] == "waiting"
assert b11.outbox({"by": "inspector", "op": "approval_owner_tap", "key": "q-hard5", "via": "console", "answer": "לא"}) == "dropped" and b11.approvals.s["q-hard5"]["state"] == "closed"

# ---- 8. Claude Duet: a message relayed by the owner's Claude is text, not his login: it never counts, in any route ----
for via in ("duet", "claude-duet", "orchestrator-chat", "hc", "slack", "comment"):
    assert MOK.card_refusal(via, ("OPEN", HEAD), HEAD) == MOK.WHY_RELAY, f"merge card: a relayed answer via {via!r} is refused"
assert MOK.card_refusal("console", ("OPEN", HEAD), HEAD) == "" and MOK.card_refusal("chat-card", ("OPEN", HEAD), HEAD) == "", "the owner's console login (page or the Claude chat card) is the only owner source"
assert MOK.card_refusal("chat-card", ("OPEN", NEW), HEAD) == MOK.WHY_MOVED, "a changed PR head: refused"
b12, o12, H12 = mk(); b12.approvals.expect(KEY, "A", ref=HEAD, action=ACT, kind="merge_ok")
b12.handle(msg(f'ROY APPROVE {KEY} "yes"', user="U0DUET001")); b12.handle(msg(f'ROY CODE ABCDEFGH "yes, {ACT}"', user="U0DUET001", ts="9.2"))
assert not counted(o12), "a Duet / other-agent sender is not the verified dot id"

# ---- 9. dot_request: a merge-OK request is class A and needs its head and exact action; the console card is made first ----
ops, cards = [], []
assert DR.request("q-dr3553", "A", "Merge the change? Recommended: yes.", HEAD, post=lambda w, t, **kw: cards.append(w), queue=ops.append, action=ACT, kind="merge_ok", seen={}) == "ok"
assert ops[0]["kind"] == "merge_ok" and ops[0]["ref"] == HEAD and ops[0]["action"] == ACT and cards == [f"dot-{HEAD}"]
assert DR.request("q-dr3554", "B", "x", HEAD, post=lambda w, t, **kw: 1, queue=ops.append, action=ACT, kind="merge_ok", seen={}) == "refused", "merge OK is class A"

# ---- 10. roy_push: a merge card now reaches the Dot (this replaces #3114), once per PR head, and is registered through `route` with the exact head ----
def mcard(key="a1b2c3d4e5f6", n=2197, head=HEAD):
    return {"key": key, "window": f"#{n}", "text": "", "at": "", "en": f"Merge OK for PR {n} head {head}? It changes one test file and the checks are green. Recommended: yes, merge."}
class Sink:
    def __init__(s): s.posts, s.alarms, s.closed, s.routed = [], [], [], []
    def post(s, t): s.posts.append(t); return True
    def alarm(s, k, m): s.alarms.append((k, m))
    def close(s, k): s.closed.append(k)
    def route(s, c, rev, pid): s.routed.append((c["key"], rev, pid))
def run(cards, st, t, s, **kw): return RP.push_tick(cards, st, t, s.post, s.alarm, close=s.close, route=s.route, **kw)
for priv in (False, True):
    st, s = {}, Sink(); run([mcard()], st, 1000.0, s, private=priv)
    assert len(s.posts) == 1 and "PR 2197" in s.posts[0] and HEAD[:12] in s.posts[0], "the merge card is pushed to the Dot with its PR and head"
    assert (len(s.routed) == 1 and s.routed[0][1] == HEAD) if priv else not s.routed
st, s = {}, Sink(); run([mcard()], st, 1000.0, s, private=True); run([mcard()], st, 1100.0, s, private=True); assert len(s.posts) == 1, "once per head"
run([mcard(head=NEW)], st, 1200.0, s, private=True); assert len(s.posts) == 2 and s.routed[-1][1] == NEW and len(s.closed) == 1, "a new head: new push, the old head's approval closed"
run([], st, 1300.0, s, private=True); assert len(s.closed) == 2, "an answered or retired card closes its approval"
import re
assert "ROY APPROVE" in s.posts[0] and re.search(r"ROY APPROVE oq-a1b2c3d4e5f6-[0-9a-f]{6}", s.posts[0]), "the push tells the Dot the exact line to relay"

# ---- 11. the real glue fed by REAL owner_q.body() output (#877: on GitHub a card holds only the console pointer and, for a merge card, the machine marker; the text is in the private
#         local store `texts`). Orchestrator FIX 12 Dec 05:04: a merge card is found by its marker; other cards get their real text from the store. A merge card registers as class A
#         bound to its full head; money / key / delete / privacy cards register as class B with their owner_q key (qkey): the Dot yes alone does NOT count (owner answer 12 Dec),
#         only with his console / chat-card yes; a card with numbered options or with no stored text is not registered ----
import owner_q as _oq, slack_io as _sio, dot_digest as _dd
FULL = "c" * 40
MQ = MOK.question(2197, FULL, "Tier R rule", "VERDICT: PASS", "o/r")
SRC = [("aaaaaaaaaaaa", "#2197", MQ, "Merge OK for PR 2197 - Tier R rule. Recommended: yes"),
       ("bbbbbbbbbbbb", "#901", "לשלם את החשבון החודשי? כן", "Pay the monthly invoice? This is a money question. Recommended: yes."),
       ("cccccccccccc", "#902", "לתת הרשאה למפתח הסודי? כן", "Give the secret key permission? Recommended: yes. Key and login."),
       ("dddddddddddd", "#903", "למחוק את הנתונים לצמיתות? כן", "Delete the data for good? Recommended: no."),
       ("eeeeeeeeeeee", "#904", "לשתף את המשחק של הילד? כן", "Share the kid's play with a stranger? Privacy. Recommended: no."),
       ("ffffffffffff", "#905", "איזה כפתור? 1) קטן 2) גדול", "Which button? 1) small 2) big. Recommended: 1."),
       ("111111111111", "#906", "שאלה בלי טקסט שמור", "")]                       # no entry in the private store: only the pointer is known
_oq.console_link = lambda: ""
cs = [{"body": _oq.body(k, w, q), "createdAt": "2026-12-11T10:00:00Z", "url": "u", "author": {"login": "igalgerman"}} for k, w, q, en in SRC]
assert all(RP.CONSOLE_POINTER in c["body"] and "Pay the monthly" not in c["body"] for c in cs), "real cards hold the console pointer, never the text"
TX = {k: {"text": q, "en": en} for k, w, q, en in SRC if en}
real = _oq.open_questions(cs)
assert len(real) == 7 and all("kind" not in c for c in real) and all(c["text"].startswith(RP.CONSOLE_POINTER) for c in real), "a real card carries no kind and only the pointer as text"
assert real[0]["mark"] == [2197, FULL] and not any("mark" in c for c in real[1:]), "the merge card carries its machine marker"
assert RP.is_merge_card(real[0]) and not any(RP.is_merge_card(c) for c in real[1:]), "merge card found by its marker, not by text"
q = []; p = []
_oq.question_comments = lambda *a, **k: cs; _oq._state = lambda: {"texts": TX}; _sio.queue_as = lambda op, who: q.append(op); _dd.slack_post = lambda run, t: p.append(t) or True
RP._private = lambda: True; RP.tick(now=1000.0)
exp = [o for o in q if o.get("op") == "approval_expect"]
assert len(p) == 7, "every card is still pushed so the Dot can show it"
assert "Pay the monthly invoice" in p[1], "the push carries the real text from the private store"
ea = [o for o in exp if o["cls"] == "A"]
assert len(ea) == 1 and ea[0]["kind"] == "merge_ok" and ea[0]["ref"] == FULL and ea[0]["action"] == f"merge PR 2197 head {FULL}" and "aaaaaaaaaaaa" in ea[0]["key"], exp
assert not [o for o in exp if o["cls"] == "A" and not o.get("kind")], "RED1 stays: no class A plain-yes registration for money / key / delete / privacy / option cards"
eb = [o for o in exp if o["cls"] == "B"]
assert sorted(o["key"][3:15] for o in eb) == ["bbbbbbbbbbbb", "cccccccccccc", "dddddddddddd", "eeeeeeeeeeee"] and all(not o.get("kind") and o["action"] and o["qkey"] == o["key"][3:15] for o in eb), eb
assert not [o for o in exp if "ffffffffffff" in o["key"] or "111111111111" in o["key"]] and "ROY APPROVE" not in p[5] and "ROY APPROVE" not in p[6], "options card and a card with no stored text: console-only"
for pushed in p[:5]: assert "ROY APPROVE oq-" in pushed, "the push tells the Dot the exact line to relay"
assert "read back to him" in p[0] and "hard stop" not in p[0].split("ANSWER ROUTE:")[1], "class A (merge card): his Dot yes counts and is read back"
for pushed in p[1:5]:
    r = pushed.split("ANSWER ROUTE:")[1]; assert "counts ONLY together with his yes on the console card" in r and "noted, not counted" in r and "read back to him" not in r, "class B: the Dot is told it counts only with his console yes: " + r
# without the private store a merge card is still a merge card (marker), the other cards are not registered at all
q2, p2 = [], []
RP.push_tick(_oq.open_questions(cs), {}, 1000.0, lambda t: p2.append(t) or True, lambda k, m: None, close=lambda k: None, route=lambda c, rev, pid: q2.append(RP.route_op(c, rev, pid)), private=True)
assert [o["cls"] for o in q2 if o] == ["A"] and q2[0]["ref"] == FULL, "no stored text: only the merge card (by its marker) is registered; never class B with an empty ref"
# the real ops reach the bridge: a plain Dot yes to the money card alone does not count; with his console answer on that card (qkey) it does; the options card is not registered
b13, o13, H13 = mk()
for o in exp: assert b13.outbox({"by": "inspector", **o}) == "queued", o
mk_b = next(o["key"] for o in eb if "bbbbbbbbbbbb" in o["key"]); b13.handle(msg(f'ROY APPROVE {mk_b} "yes"')); assert not counted(o13), "relayed plain yes does not approve the class B card"
assert [x for x in o13.posted if "Noted, not yet counted" in x[1] and "console card" in x[1]], "the owner is told his Dot yes waits for the console yes"
assert b13.outbox({"by": "inspector", "op": "approval_owner_tap", "key": "bbbbbbbbbbbb", "via": "console", "answer": "כן"}) == "queued" and len(counted(o13)) == 1 and mk_b in counted(o13)[0][1], "his console yes on the card completes it"
mk_c = next(o["key"] for o in eb if "cccccccccccc" in o["key"])
assert b13.outbox({"by": "inspector", "op": "approval_owner_tap", "key": "cccccccccccc", "via": "console", "answer": "לא"}) == "dropped"; b13.handle(msg(f'ROY APPROVE {mk_c} "yes"', ts="9.3")); assert len(counted(o13)) == 1, "his console no closes it"
b13.handle(msg('ROY APPROVE oq-ffffffffffff-123456 "yes"', ts="9.2")); assert len(counted(o13)) == 1, "the unregistered options card does not count"

# ---- 12. a hard stop requested by dot_request (console card + registration, class B): the Dot yes alone does not count; console_mirror.pull sends the owner's console answer
#         (his yes completes it, a NO closes the approval) ----
import console_mirror as CM, qwin as QW, contextlib
ops12 = []; _sio.queue_as = lambda op, who: ops12.append(op)
b14, o14, H14 = mk(); WIN_TEXT = "Pay the invoice? Recommended: yes."
dq = []; assert DR.request("q-hard9", "B", WIN_TEXT, "", post=lambda w, t, **kw: 1, queue=dq.append, seen={}) == "ok"
QK = dq[0]["qkey"]; assert QK == _oq.key_of("dot-q-hard9", WIN_TEXT), "the op carries the console card's key"
assert b14.outbox({"by": "inspector", **dq[0]}) == "queued"
dot_yes(b14, "q-hard9"); assert not counted(o14), "the Dot yes alone never counts for a hard stop"; assert b14.approvals.owner_tap(QK, "console", "yes") and len(counted(o14)) == 1 and "q-hard9" in counted(o14)[0][1]
class Net:
    def __init__(s): s.rows = []
    def http(s, method, url, key, body=None): return 200, {"questions": s.rows}
net = Net(); CM.http = net.http
answers = []; QW.answer = lambda key, text, via="", repo="", **k: answers.append((key, via)) or {}
_oq.in_repo = lambda repo: contextlib.nullcontext()
import runner as R
CONF = {"url": "https://c.test", "push_key": "pk", "read_key": "rk"}
for via in ("console", "chat-card"):
    ops12.clear(); answers.clear(); net.rows = [{"repo": R.REPO, "key": QK, "answer": "לא", "via": via, "answered_at": 1}]
    CM.pull({R.REPO: {QK}}, CONF, {}); assert answers == [(QK, via)] and ops12 == [{"op": "approval_owner_tap", "key": QK, "via": via, "answer": "לא"}], (via, ops12)
# the words matter: the owner's console NO (or anything but a plain yes, or no words at all) BEFORE the Dot yes -> closed, audited, the Dot yes cannot count
for words in ("לא", "no", "לא עכשיו", "yes but not today", "כן אבל רק מחר", "", None, "2) לא"):
    b16, o16, H16 = mk(); dq16 = []; assert DR.request("q-hard8", "B", "Pay the invoice? Recommended: yes.", "", post=lambda w, t, **kw: 1, queue=dq16.append, seen={}) == "ok"
    assert b16.outbox({"by": "inspector", **dq16[0]}) == "queued"
    assert b16.outbox({"by": "inspector", "op": "approval_owner_tap", "key": dq16[0]["qkey"], "via": "console", **({} if words is None else {"answer": words})}) == "dropped", words
    assert any(e["action"] == "owner_tap" and e["result"] == "refused" and "not a plain yes" in e["why"] for e in audit(H16)), f"audited refusal for {words!r}"
    assert b16.approvals.s["q-hard8"]["state"] == "closed" and any("not a plain yes" in x[1] for x in held(b16)), "the approval is closed and the inspector told (in the dot digest, #5038)"
    dot_yes(b16, "q-hard8", ts="8.9"); assert not counted(o16) and not readbacks(o16), f"closed by console answer {words!r}: a later Dot yes cannot count"
# end to end through console_mirror.pull with a console NO before the Dot yes
b17, o17, H17 = mk(); dq17 = []; DR.request("q-hard7", "B", "Delete it for good? Recommended: no.", "", post=lambda w, t, **kw: 1, queue=dq17.append, seen={}); b17.outbox({"by": "inspector", **dq17[0]})
ops12.clear(); net.rows = [{"repo": R.REPO, "key": dq17[0]["qkey"], "answer": "לא", "via": "console", "answered_at": 1}]; CM.pull({R.REPO: {dq17[0]["qkey"]}}, CONF, {})
assert ops12 and ops12[0]["answer"] == "לא" and b17.outbox({"by": "inspector", **ops12[0]}) == "dropped"; dot_yes(b17, "q-hard7"); assert not counted(o17), "a console NO first: the hard stop never counts"
# an answer to a card with no dot approval: dropped silently (nothing audited, nothing counted)
b15, o15, H15 = mk(); n_before = len(audit(H15)); assert b15.outbox({"by": "inspector", "op": "approval_owner_tap", "key": "999999999999", "via": "console"}) == "dropped" and len(audit(H15)) == n_before
ops12.clear(); CM.tap_hard_stop("999999999999", "console"); assert ops12 and ops12[0]["via"] == "console"

# ---- 18. expiry has a re-ask: a late yes does not count and tells the owner; a stale registration of a still-open card is pushed and registered again with a fresh pid ----
now[0] = 1000.0
b18, o18, H18 = mk(); b18.approvals.expect(KEY, "A", ref=HEAD, action=ACT, kind="merge_ok"); now[0] += DA.APPROVE_S + 1
b18.handle(msg(f'ROY APPROVE {KEY} "yes"')); assert not counted(o18) and not readbacks(o18), "a late yes does not count"
nc = [p for p in o18.posted if p[0] == DCH and "Not counted" in p[1] and ACT in p[1] and "asked again" in p[1]]; assert len(nc) == 1, "the owner gets a plain read-back: not counted, asked again: " + str(o18.posted)
b18.handle(msg(f'ROY APPROVE {KEY} "yes"', ts="9.2")); assert len([p for p in o18.posted if "Not counted" in p[1]]) == 1 and not counted(o18), "one use per pid: the spent pid says nothing more and never counts"
assert not b18.approvals.expect(KEY, "A", ref=HEAD, action=ACT, kind="merge_ok"), "a spent pid is never re-registered"
KEY3 = "oq-a1b2c3d4e5f6-333333"
assert b18.approvals.expect(KEY3, "A", ref=HEAD, action=ACT, kind="merge_ok"), "the same head can be registered again under a fresh pid"
b18.handle(msg(f'ROY APPROVE {KEY3} "yes"', ts="9.3")); assert len(counted(o18)) == 1 and ACT in counted(o18)[0][1], "the fresh pid counts"
# expect replaces an expired OPEN record (same pid or same head), never a live one
b19, o19, H19 = mk(); assert b19.approvals.expect(KEY, "A", ref=HEAD, action=ACT, kind="merge_ok"); assert not b19.approvals.expect(KEY3, "A", ref=HEAD, action=ACT, kind="merge_ok"), "a live record of the head blocks a second one"
now[0] += DA.APPROVE_S + 1; assert b19.approvals.expect(KEY3, "A", ref=HEAD, action=ACT, kind="merge_ok"), "an expired open record is replaced"
assert b19.approvals.expect(KEY3, "A", ref=HEAD, action=ACT, kind="merge_ok") is False, "now live again: no duplicate"
now[0] += DA.APPROVE_S + 1; assert b19.approvals.expect(KEY3, "A", ref=HEAD, action=ACT, kind="merge_ok"), "same pid expired and open: replaced"
b19.handle(msg(f'ROY APPROVE {KEY} "yes"', ts="9.4")); assert not counted(o19), "the old pid cannot count"
# roy_push: stale registration, card still open on the same head -> push again + register with a fresh pid, old pid closed; not before the limit; hard-stop-free cards unchanged
st, s = {}, Sink(); run([mcard()], st, 1000.0, s, private=True); first = s.routed[0][2]
run([mcard()], st, 1000.0 + DA.APPROVE_S, s, private=True); assert len(s.posts) == 1 and len(s.routed) == 1, "not yet expired: nothing new"
run([mcard()], st, 1000.0 + DA.APPROVE_S + 5, s, private=True)
assert len(s.posts) == 2 and len(s.routed) == 2 and s.routed[1][2] != first and s.routed[1][1] == HEAD and s.closed == [first], "expired and still open: pushed and registered again with a fresh pid, old pid closed"
assert s.routed[1][2] in s.posts[1] and first not in s.posts[1], "the new push names the fresh pid"
run([mcard()], st, 1000.0 + DA.APPROVE_S + 10, s, private=True); assert len(s.posts) == 2, "once per expiry"
run([mcard()], st, 1000.0 + 2 * DA.APPROVE_S + 10, s, private=True); assert len(s.posts) == 3 and len({r[2] for r in s.routed}) == 3, "and again after the next expiry"
st, s = {}, Sink(); run([mcard()], st, 1000.0, s, private=False); run([mcard()], st, 1000.0 + 3 * DA.APPROVE_S, s, private=False); assert len(s.posts) == 1, "no private channel = nothing registered = no re-ask"
st, s = {}, Sink(); run([mcard()], st, 1000.0, s, private=True); run([], st, 1000.0 + DA.APPROVE_S + 5, s, private=True); assert len(s.posts) == 1, "a card that is no longer open is not asked again"
now[0] = 1000.0

print("test_owner_approvals_3553: all ok")
