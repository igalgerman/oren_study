"""#1887 approval through the dot: ROY APPROVE + FACTORY CONFIRM (class A: merge-OK, T2), hard stops (class B): #3553 (owner answer 12 Dec, #3553 re-spec) the plain dot yes counts only with the owner's console / chat-card yes (no 👍). Fakes only.
Run: python3 tools/runner/test_dot_approve.py"""
import os, sys, tempfile, json
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import slack_bridge as B, tiers as TI, dot_approve as DA
import dot_approve as _DAsw; _DAsw.CARDS_TO_DOT = True      # #4467 this suite tests the mirror itself, so the switch is on (test_no_card_mirror_4467 tests it off)

OWNER, DOT, OTHER, DCH, ICH = "U0OWNER01", "U0DOT0001", "U0OTHER01", "C0DOTCHAN1", "C0INSPECT1"
now = [1000.0]
class Out:
    def __init__(s): s.sent, s.posted, s.flags = [], [], []
    def send(s, role, text): s.sent.append((role, text)); return 0
    def post(s, ch, text): s.posted.append((ch, text)); return f"card{len(s.posted)}"
    def flag(s, w): s.flags.append(w)
def mk():
    out = Out(); H = tempfile.mkdtemp(prefix="tiers-")
    br = B.Bridge(OWNER, send=out.send, flag=out.flag, names=[], clock=lambda: now[0], api_topics=object(), post=out.post)
    br.dot_channel = DCH; br.tiers = TI.Tiers(H, {"owner": OWNER, "dot": DOT}, alarm=lambda m: None, clock=lambda: now[0])
    br.approvals = DA.Approvals(br.state.setdefault("approvals", {}), br, card_channel=ICH, clock=lambda: now[0], names=[])
    return br, out, H
def msg(text, user=DOT, ch=DCH, ts="9.1", **kw):
    return {"envelope_id": "E", "type": "events_api", "payload": {"event": {"type": "message", "user": user, "channel": ch, "text": text, "ts": ts, **kw}}}
def react(user, ts, ch=ICH): return {"envelope_id": "E", "type": "events_api", "payload": {"event": {"type": "reaction_added", "user": user, "reaction": "+1", "item": {"type": "message", "channel": ch, "ts": ts}}}}
def audit(H): return [json.loads(l) for l in (TI.home(H) / "audit" / "actions.jsonl").read_text(encoding="utf-8").splitlines()] if (TI.home(H) / "audit" / "actions.jsonl").exists() else []
def held(br): return [("inspector", t) for t in (br.noise.st.get("alarm_hold") or {}).get("items", [])]      # #5038 these alarms wait for the 3 h dot digest
def counted(out): return [s for s in out.sent if "DOT APPROVAL COUNTS" in s[1]]

# ---- #2865 class A: ROY APPROVE from the verified dot counts at once, no FACTORY CONFIRM step; audited with quote and sender=dot-relay ----
br, out, H = mk(); assert br.approvals.expect("q-merge1", "A")
br.handle(msg('ROY APPROVE q-merge1 "yes go ahead"'))
assert not any(p[1].startswith("FACTORY CONFIRM") for p in out.posted), "no second step is asked"
c = counted(out); assert len(c) == 1 and "q-merge1" in c[0][1] and "yes go ahead" in c[0][1], "counts once, with the quote"
assert any(e["action"] == "dot_approval" for e in audit(H)), "audited"
br.handle(msg('ROY APPROVE q-merge1 "yes again"', ts="9.3")); assert len(counted(out)) == 1, "counts once"

# ---- refused: other sender, unknown key, no explicit yes, closed question, hard kind ----
br, out, H = mk(); br.approvals.expect("q-aaa", "A")
br.handle(msg('ROY APPROVE q-aaa "yes fake"', user=OTHER)); assert not counted(out), "approval from another user is refused"
br.handle(msg('ROY APPROVE q-aaa "yes fake"', user=OWNER, ts="9.1")); assert not counted(out), "the owner's own id is not the relay"
br.handle(msg('ROY APPROVE q-zzz "yes x"', ts="9.2")); assert not counted(out), "unknown question key refused"
br.handle(msg('ROY APPROVE q-aaa ""', ts="9.3")); assert not counted(out), "no quote refused"
br.handle(msg('ROY APPROVE q-aaa "not sure, maybe later"', ts="9.4")); assert not counted(out), "no explicit yes refused"
br.handle(msg('ROY APPROVE q-aaa "yes, token xoxb-123456789012-abcdefghijkl"', ts="9.5")); assert not counted(out), "secret in the words refused"
for i, w in enumerate(("ok but not yet", "merge later", "ok do not merge", "yes, if the tests pass", "ok don't merge", "yes wait until Monday")):
    br.handle(msg(f'ROY APPROVE q-aaa "{w}"', ts=f"8.{i}")); assert not counted(out), f"a condition or negation after the yes does not count: {w}"
for i, w in enumerate(("yes when the tests pass", "yes once CI is green", "yes, as soon as Dan checks", "ok, tonight", "ok cancel it", "approve... actually reject", "merge #2891 instead", "ok?", "ok I'll think", "ok אבל לא עכשיו", "yes please but wait", "כן אבל לא עכשיו", "ok please do it later")):
    br.handle(msg(f'ROY APPROVE q-aaa "{w}"', ts=f"7.{i}")); assert not counted(out), f"allow list: not a plain yes: {w}"
assert any("DOT APPROVAL DOES NOT COUNT" in x[1] for x in held(br)) and not any("DOES NOT COUNT" in x[1] for x in out.sent), "a refused conditional answer is held for the inspector's dot digest (#5038)"
br.approvals.close("q-aaa"); br.handle(msg('ROY APPROVE q-aaa "yes go"', ts="9.6")); assert not counted(out), "closed question refused"
br, out, H = mk(); assert not br.approvals.expect("q-hk1", "A", kind="money", action="pay 5") and not br.approvals.s, "hard kind: no record"
br.handle(msg('ROY APPROVE q-hk1 "yes pay"')); assert not counted(out), "a hard-stop kind never counts from the dot"

for i, w in enumerate(("ok", "yes", "Yes, please!", "ok go ahead", "approve it", "merge it now", "yes approved", "כן", "מאשר מיזוג")):
    br, out, H = mk(); br.approvals.expect("q-yes1", "A"); br.handle(msg(f'ROY APPROVE q-yes1 "{w}"', ts=f"6.{i}")); assert len(counted(out)) == 1, f"allow list: a plain yes counts: {w}"

# ---- class B (#3553, owner answer 12 Dec, #3553 re-spec): no thumbs-up card; a plain dot yes counts only with the owner's console yes; the old ROY CONFIRM step is refused ----
br, out, H = mk(); br.approvals.expect("q-hard", "B")
assert not [p for p in out.posted if p[0] == ICH], "no card for a thumbs-up any more"
br.handle(msg('ROY APPROVE q-hard "force push ok"')); br.handle(msg('ROY CONFIRM q-hard yes "yes me"', ts="9.2"))
assert not counted(out), "B: words that are not a plain yes never count, and ROY CONFIRM is no second step"
br.handle(msg('ROY APPROVE q-hard "yes"', user=OTHER, ts="9.3")); assert not counted(out), "another sender does not count"
br.handle(msg('ROY APPROVE q-hard "yes"', ts="9.4")); assert not counted(out), "B: the plain dot yes alone never counts (owner answer 12 Dec, #3553 re-spec)"
assert br.approvals.owner_tap("q-hard", "console", "yes") and len(counted(out)) == 1, "B: counts with the owner's own console yes"
br.handle(msg('ROY APPROVE q-hard "yes"', ts="9.5")); assert len(counted(out)) == 1, "one use"

# ---- #1961 a dot request with text: the same text to Slack (dot channel); one request per key and per PR head; ACK opens nothing ----
T = "Merge the change for PR 5? Recommended: yes. It only changes a test."
b2, o2, H2 = mk()
assert b2.approvals.expect("q-card1", "A", text=T, ref="pr-5-abc")
assert [p for p in o2.posted if p[0] == DCH and p[1] == T], "the same text goes to Slack (dot channel)"
assert not b2.approvals.expect("q-card1", "A", text=T, ref="pr-5-abc"), "same key: no second request"
assert not b2.approvals.expect("q-card2", "A", text=T, ref="pr-5-abc"), "same PR head while open: no second request"
assert b2.approvals.expect("q-card3", "A", text=T, ref="pr-5-def"), "a new head is a new request"
n = len(o2.posted)
assert not b2.approvals.expect("q-bad1", "A", text="token xoxb-123456789012-abcdefghijkl", ref="r9") and len(o2.posted) == n, "a secret in the text: refused, nothing posted"
b2.handle(msg("ROY ACK q-card1")); assert not counted(o2) and b2.approvals.s["q-card1"]["state"] == "waiting", "ROY ACK opens no gate"
b3, o3, H3 = mk(); assert b3.approvals.expect("q-plain1", "A") and not o3.posted, "no text: old behaviour, no post"
# ---- dot_request.py: console card (owner_q.post, one window per ref) + the queued Slack op; test request shows as card ----
import dot_request as DR
cardsq, ops = [], []
assert DR.request("q-dr001", "A", "Merge PR 7? Recommended: yes.", "pr-7-aa", post=lambda w, t, **k: cardsq.append((w, t)), queue=ops.append) == "ok"
assert cardsq == [("dot-pr-7-aa", "Merge PR 7? Recommended: yes.")] and ops == [{"op": "approval_expect", "key": "q-dr001", "cls": "A", "text": "Merge PR 7? Recommended: yes.", "ref": "pr-7-aa", "qkey": DR.owner_q.key_of("dot-pr-7-aa", "Merge PR 7? Recommended: yes.")}]
assert DR.request("bad", "A", "x", post=lambda *a: 1 / 0, queue=lambda i: 1 / 0) == "refused" and DR.request("q-dr002", "C", "x") == "refused" and DR.request("q-dr003", "A", " ") == "refused"
# #1968: scan BEFORE the card (nothing reaches GitHub, nothing queued, log has the kind only); one card per ref; a moved head = a new card
DUMMY = "Dummykid"; logs = []; cq2, ops2, seen = [], [], {}
kw = dict(post=lambda w, t, **k: cq2.append((w, t)), queue=ops2.append, seen=seen, names=[DUMMY], log=logs.append)
assert DR.request("q-dr010", "A", f"Merge PR 8? {DUMMY} asked. Recommended: yes.", "pr-8-aa", **kw) == "blocked" and not cq2 and not ops2 and not seen
assert DR.request("q-dr011", "A", "Merge PR 8? token: abcdef123456 here", "pr-8-aa", **kw) == "blocked" and not cq2 and not ops2
assert len(logs) == 2 and "name" in logs[0] and "secret" in logs[1] and not any(DUMMY in l or "abcdef123456" in l for l in logs), logs
assert DR.request("q-dr012", "A", "Merge PR 8? Recommended: yes.", "pr-8-aa", **kw) == "ok" and len(cq2) == 1
assert DR.request("q-dr013", "A", "Merge PR 8 now, still yes.", "pr-8-aa", **kw) == "ok" and len(cq2) == 1, "second text, same head: no second card"
assert DR.request("q-dr014", "A", "Merge PR 8? Recommended: yes.", "pr-8-bb", **kw) == "ok" and len(cq2) == 2 and cq2[1][0] == "dot-pr-8-bb", "moved head: one new card"
# #4331 a copy of an already forwarded request (same text, new key, no ref) makes no second card and no second Dot post; a different real request / owner decision still goes
cq4, ops4, seen4 = [], [], {}
kw4 = dict(post=lambda w, t, **k: cq4.append(w), queue=ops4.append, seen=seen4)
assert DR.request("q-dr030", "A", "Merge PR 30? Recommended: yes.", **kw4) == "ok" and len(cq4) == 1 and len(ops4) == 1
lg4 = []
assert DR.request("q-dr031", "A", "Merge PR 30? Recommended: yes.", **kw4, log=lg4.append) == "duplicate" and len(cq4) == 1 and any("q-dr030" in l for l in lg4), lg4
assert DR.request("q-dr031", "A", "Merge PR 30? Recommended: yes.", **kw4) == "duplicate" and len(cq4) == 1 and len(ops4) == 1, "duplicate suppressed"
assert DR.request("q-dr032", "A", "Merge PR 31? Recommended: yes.", **kw4) == "ok" and len(cq4) == 2 and len(ops4) == 2, "a real different request still goes"
assert DR.request("q-dr033", "B", "Delete the old key? Recommended: no.", kind="delete", **kw4) == "ok" and len(ops4) == 3, "owner decision still goes"
# #4331 after the approval life the owner is asked again: same text, fresh key is a real re-ask, not a copy
import time as _t
DR.NOW = lambda: _t.time() + DA.APPROVE_S + 1
try: assert DR.request("q-dr034", "A", "Merge PR 30? Recommended: yes.", **kw4) == "ok" and len(ops4) == 4, "expired re-ask goes"
finally: DR.NOW = _t.time
# #1968 review: the real _names() path (names=None) sees the KID_NAME secret (dummy JSON) and blocks
os.environ["KID_NAME"] = json.dumps({"he": "דמיקיד", "he_nikud": "דָּמִיקִיד", "en": "Dummykid"}); os.environ["PRIVATE_NAMES_FILE"] = os.path.join(tempfile.mkdtemp(), "none.txt")
cq3, ops3, logs3 = [], [], []
assert DR.request("q-dr020", "A", "Merge PR 9? Dummykid wants it.", "pr-9-aa", post=lambda w, t, **k: cq3.append(w), queue=ops3.append, seen={}, log=logs3.append) == "blocked" and not cq3 and not ops3 and logs3 == ["blocked key=q-dr020 kind=name"], logs3
del os.environ["KID_NAME"]
src = (HERE / "dot_request.py").read_text(encoding="utf-8"); assert "gate" not in src.split('"""')[2], "dot_request opens no gate"

# ---- #2087 one-time code route (class A only): the code goes to the private owner channel, the owner types it in the dot chat, the dot relays `ROY CODE <code> "<words>"` ----
import re as _re, hashlib
H_OLD = H
OCH = "C0OWNERCH1"; ACT = "merge PR 123 head abc"; YES = "yes, merge PR 123 head abc"
def mkc():
    br, out, H = mk(); br.owner_channel = OCH; br.approvals.code_post = lambda t: br.post(OCH, t); return br, out, H      # #3767 a test sink: the production code has NO private route for a code (the owner is not on Slack), so none is issued unless a route is set
def code_of(out):
    m = [_re.search(r"code ([A-Z2-9]{8})\b", p[1]) for p in out.posted if p[0] == OCH]; return m[-1].group(1) if m and m[-1] else None
def line(code, words, ts="9.1", user=DOT): return msg(f'ROY CODE {code} "{words}"', user=user, ts=ts)

# valid code + matching action: counts ONCE, with the quote; the code only went to the owner channel, never the dot channel
br, out, H = mkc(); assert br.approvals.expect("q-code1", "A", action=ACT)
code = code_of(out); assert code, "the code is posted to the private owner channel"
assert all(code not in p[1] for p in out.posted if p[0] != OCH), "the code never goes to the dot channel"
assert ACT in [p for p in out.posted if p[0] == OCH][0][1] and "30 min" in [p for p in out.posted if p[0] == OCH][0][1], "owner sees the exact action and the expiry"
br.handle(line(code, YES)); c = counted(out)
assert len(c) == 1 and "q-code1" in c[0][1] and YES in c[0][1] and "one-time code" in c[0][1], "a valid code with the matching action records the approval once"
br.handle(line(code, YES, ts="9.2")); assert len(counted(out)) == 1, "a used code is refused"
a = audit(H); line_ = [e for e in a if e["action"] == "dot_code" and e["why"].startswith("approved")]
assert len(line_) == 1 and DOT in line_[0]["why"] and ACT in line_[0]["why"] and "at" in line_[0], "audit line: who, when, code (hash only), action"
assert code not in json.dumps(a) and code not in json.dumps(br.state), "no code in the audit log or the saved state (hash only)"
assert any("used" in e["why"] for e in a if e["result"] == "refused"), "the used code is refused with a reason"

# every refusal: wrong code, expired, changed action, unverified sender, closed question, hard stop (each with its reason, nothing counted)
def refused(H, word): return [e for e in audit(H) if e["action"] == "dot_code" and e["result"] == "refused" and word in e["why"]]
br, out, H = mkc(); br.approvals.expect("q-code2", "A", action=ACT); code = code_of(out)
br.handle(line("ZZZZZZZZ", YES)); assert not counted(out) and refused(H, "wrong code"), "wrong code"
br.handle(line(code, YES, user=OTHER, ts="9.2")); assert not counted(out) and refused(H, "unverified"), "unverified sender"
br.handle(line(code, YES, user=OWNER, ts="9.3")); assert not counted(out), "even the owner's own id is not the relay: only the verified dot id carries it"
br.handle(line(code, "yes, merge PR 124 head abc", ts="9.4")); assert not counted(out) and refused(H, "action"), "changed action text"
br.handle(line(code, "merge PR 123 head abc", ts="9.5")); assert not counted(out) and refused(H, "confirmation"), "no explicit yes"
br.handle(line(code, "no, merge PR 123 head abc", ts="9.6")); assert not counted(out), "a no is not a yes"
now[0] += 31 * 60; br.handle(line(code, YES, ts="9.7")); assert not counted(out) and refused(H, "expired"), "expired code (30 min)"
br, out, H = mkc(); br.approvals.expect("q-code3", "A", action=ACT); code = code_of(out)
br.approvals.close("q-code3"); br.handle(line(code, YES)); assert not counted(out) and refused(H, "closed"), "closing the question revokes the code"
br, out, H = mkc(); br.approvals.expect("q-code4", "A", action=ACT); old = code_of(out)
br.approvals.expect("q-code5", "A", action="merge PR 124 head def"); assert br.approvals.issue_code("q-code4", "merge PR 123 head zzz"); new = code_of(out)
br.handle(line(old, YES)); assert not counted(out) and refused(H, "wrong code"), "a changed action replaces the code: the old one is refused"
br.handle(line(new, "yes, merge PR 123 head zzz")); assert len(counted(out)) == 1, "the new code with the new action counts"
br, out, H = mkc(); assert br.approvals.expect("q-hard2", "B", action=ACT) and code_of(out) is None, "hard stops get no code (script-only / old B route)"
assert [e for e in audit(H) if e["action"] == "dot_code" and e["result"] == "refused" and "hard" in e["why"]], "hard stop refused with a reason"
br.handle(line("ABCDEFGH", YES)); assert not counted(out)
br, out, H = mk(); assert br.approvals.expect("q-noch1", "A", action=ACT) and not any(_re.search(r"[A-Z2-9]{8}", p[1]) for p in out.posted), "no private owner channel: no code anywhere else"
assert br.approvals.s["q-noch1"]["state"] == "waiting", "the old route stays open"
assert [e for e in audit(H) if e["action"] == "dot_code" and e["result"] == "refused" and "no private route" in e["why"]], "#3767 no code route: the refusal is audited with its reason"
br, out, H = mk(); br.owner_channel = OCH; br.approvals.expect("q-noch2", "A", action=ACT); assert not [p for p in out.posted if p[0] == OCH] and "out:owner-code-no-route" in out.flags, "#3767 even with an owner channel id set, no code goes there (flagged, not silent)"
br, out, H = mkc(); br.approvals.expect("q-code6", "A", text="Merge PR 123? Recommended: yes.", action=ACT)
# a plain relay without a code is not an approval (words alone, wrong shape, the old APPROVE line on a code question)
for i, t in enumerate([YES, 'ROY CODE "' + YES + '"', f'ROY CODE {code_of(out)} {YES}', 'ROY CODE abc "' + YES + '"']):
    br.handle(msg(t, ts=f"8.{i}")); assert not counted(out), t
bad, ob, Hb = mkc(); assert not bad.approvals.expect("q-code7", "A", action='merge "it"') and code_of(ob) is None, "an action with a quote mark is refused"
b9, o9, H9 = mkc(); assert b9.approvals.expect("q-code8", "A", action="token xoxb-123456789012-abcdefghijkl") is False and not o9.posted, "a secret in the action: nothing posted"

# the inspector's ops reach it: approval_expect with an action issues the code, approval_close revokes it; dot_request --action queues the action
br, out, H = mkc(); assert br.outbox({"by": "inspector", "op": "approval_expect", "key": "q-op-001", "cls": "A", "action": ACT}) == "queued" and code_of(out)
cc = code_of(out); assert br.outbox({"by": "inspector", "op": "approval_close", "key": "q-op-001"}) == "queued"
br.handle(line(cc, YES)); assert not counted(out), "approval_close revokes the code"
import dot_request as DR2
ops2 = []; assert DR2.request("q-dr101", "A", "Merge PR 123?", "pr-123-abc", post=lambda w, t, **k: 1, queue=ops2.append, action=ACT) == "ok" and ops2[0]["action"] == ACT
# ---- #2197 the route for every plain card kind: merge_ok (Tier R PR head), keep_question (options), design_override; hard-stop kinds refused with one line ----
import dot_request as DR3
PR_ACT = "merge PR 2197 head abc1234"
KINDS = {      # kind -> (expect kwargs, the exact action a code is for, the words the owner types)
    "keep_question": (dict(options=["use the small button", "keep the big button"]), "answer q-kind-keep_question option 2: keep the big button"),
    "design_override": (dict(action="override notice d-12: use option B, opens a new issue"), "override notice d-12: use option B, opens a new issue"),
    "parent_action": (dict(action="pause_today"), "pause_today"),      # #2330
}
def owner_posts(out): return [p[1] for p in out.posted if p[0] == OCH]
def code_for(out, action):
    for t in owner_posts(out):
        for m in _re.finditer(r"code ([A-Z2-9]{8}) for: (.*?)\.(?:\n|$| To )", t):
            if m.group(2) == action: return m.group(1)
for kind, (kw2, act) in KINDS.items():
    key = f"q-kind-{kind}"; Y = f"yes, {act}"
    def fresh():
        br, out, H = mkc(); assert br.approvals.expect(key, "A", text="plain words", kind=kind, **kw2), kind
        return br, out, H, code_for(out, act)
    br, out, H, code = fresh()
    assert code, f"{kind}: the owner channel shows a code for the exact action"
    post = " ".join(owner_posts(out)); assert act in post and "30 min" in post and "one use" in post, f"{kind}: exact action, expiry and one-time use are shown"
    assert all(code not in p[1] for p in out.posted if p[0] != OCH), f"{kind}: the code never goes to the dot channel"
    br.handle(line(code, Y)); c = counted(out)
    assert len(c) == 1 and key in c[0][1] and f"kind={kind}" in c[0][1] and act in c[0][1] and "not the answer record" in c[0][1], f"{kind}: approved once, the inspector gets kind and action"
    aud = [e for e in audit(H) if e["action"] == "dot_code" and e["why"].startswith("approved")]
    assert len(aud) == 1 and f"kind={kind}" in aud[0]["why"] and DOT in aud[0]["why"] and "at" in aud[0], f"{kind}: audit line with kind, who, when"
    assert code not in json.dumps(audit(H)) and code not in json.dumps(br.state), f"{kind}: hash only"
    br.handle(line(code, Y, ts="9.2")); assert len(counted(out)) == 1 and refused(H, "already used"), f"{kind}: reused code refused"
    # each refusal: wrong code, unverified sender, owner id, changed action, no yes, expired, closed question
    br, out, H, code = fresh()
    br.handle(line("ZZZZZZZZ", Y)); assert not counted(out) and refused(H, "wrong code"), f"{kind}: wrong code"
    br.handle(line(code, Y, user=OTHER, ts="9.2")); assert not counted(out) and refused(H, "unverified"), f"{kind}: unverified sender"
    br.handle(line(code, Y, user=OWNER, ts="9.3")); assert not counted(out), f"{kind}: not the relay"
    br.handle(line(code, Y + " now", ts="9.4")); assert not counted(out) and refused(H, "action"), f"{kind}: changed action"
    br.handle(line(code, act, ts="9.5")); assert not counted(out) and refused(H, "confirmation"), f"{kind}: no explicit yes"
    now[0] += 31 * 60; br.handle(line(code, Y, ts="9.6")); assert not counted(out) and refused(H, "expired"), f"{kind}: expired"
    br, out, H, code = fresh(); br.approvals.close(key); br.handle(line(code, Y)); assert not counted(out) and refused(H, "closed"), f"{kind}: closed question"
    br, out, H, code = fresh(); br.handle(msg(Y, ts="9.8")); br.handle(msg(f"ROY APPROVE {key} \"yes\"", ts="9.9"))
    if kind == "keep_question": assert not counted(out), f"{kind}: #2918 a plain yes to several options does not count (only the code route does)"
    else: assert len(counted(out)) == 1 and not any(p[1].startswith("FACTORY CONFIRM") for p in out.posted), f"{kind}: #2865 one verified relay yes counts, no second step"
    br, out, H, code = fresh(); br.handle(msg(Y, user=OTHER, ts="9.8")); br.handle(msg(f"ROY APPROVE {key} \"{Y}\"", user=OTHER, ts="9.9"))
    assert not counted(out), f"{kind}: a relay from any other sender never counts"
# ---- #2330 parent_action: a code only for pause_today / resume_today; the counted code lets parent_actions.dot_run run exactly that action, once ----
sys.path.insert(0, str(HERE.parent)); import parent_actions as PA
if not PA.catalog(): print("ok no game tree: the parent_action part needs the catalog file (#2397), skipped"); sys.exit(0)   # INFRA-only checkout
assert set(DA.PARENT_ACTIONS) == {"pause_today", "resume_today"} == set(PA.DOT_ACTIONS), "the Dot gets codes for exactly the two actions of #2330 (not every enabled safe catalog entry)"
assert {"pause_today", "resume_today"} <= {a for a, e in PA.catalog().items() if e["enabled"] and e["tier"] == "safe"}
for bad in ("pause_timed", "next_by_topic", "send_message", "change_plan", "grant_time", "skip_now", "pause_today now", "", "delete_save", "pay_money"):
    br, out, H = mkc(); assert not br.approvals.expect("q-pa-bad", "A", kind="parent_action", action=bad) and code_of(out) is None and refused(H, "not pause_today"), f"parent_action {bad!r}: no code"
br, out, H = mkc(); assert not br.approvals.expect("q-pa-b", "B", kind="parent_action", action="pause_today") and code_of(out) is None, "class B: no code"
def pa_state(): return {"set": {"lim": {"daily": 60, "bed": 0, "today": {"d": "2000-01-01", "min": 30, "add": 15}}, "audit": []}, "time": {"2000-01-01": 420}}
req2 = lambda rid, act: {"id": rid, "action": act, "params": {}, "owner": PA.SYNTH_OWNER, "target": PA.SYNTH_TARGET}
br, out, H = mkc(); st = pa_state(); prev = json.loads(json.dumps(st["set"]["lim"]))
assert br.approvals.expect("q-pa-001", "A", kind="parent_action", action="pause_today")
rc = PA.dot_run(req2("q-pa-001", "pause_today"), st, "2000-01-01", now[0], br.approvals.s); assert rc["status"] == "sent" and rc["reason"] == "awaiting_code" and st["set"]["lim"] == prev, rc
br.handle(line(code_for(out, "pause_today"), "yes, pause_today")); assert len(counted(out)) == 1
rc = PA.dot_run(req2("q-pa-001", "resume_today"), st, "2000-01-01", now[0], br.approvals.s); assert rc["reason"] == "code_mismatch" and st["set"]["lim"] == prev, "the code was for pause_today only"
rc = PA.dot_run(req2("q-pa-001", "pause_today"), st, "2000-01-01", now[0], br.approvals.s); assert rc["ok"] and rc["status"] == "applied" and st["set"]["lim"]["today"]["min"] == 7, rc
assert br.approvals.expect("q-pa-002", "A", kind="parent_action", action="resume_today"); br.handle(line(code_for(out, "resume_today"), "yes, resume_today", ts="9.2"))
rc = PA.dot_run(req2("q-pa-002", "resume_today"), st, "2000-01-01", now[0], br.approvals.s); assert rc["ok"] and st["set"]["lim"] == prev, "exact previous value back"
br, out, H = mkc(); st = pa_state(); assert br.approvals.expect("q-pa-003", "A", kind="parent_action", action="pause_today"); now[0] += 31 * 60
rc = PA.dot_run(req2("q-pa-003", "pause_today"), st, "2000-01-01", now[0], br.approvals.s); assert rc["status"] == "expired" and st["set"]["lim"]["today"]["min"] == 30, rc
# the console card + queued op carry the kind; a plain kind must be class A and a merge-OK needs its PR head
ops3 = []; cards3 = []; assert DR3.request("q-dr300", "A", "Merge PR 2197?", "pr-2197-abc1234", post=lambda w, t, **k: cards3.append(w), queue=ops3.append, action=PR_ACT, kind="merge_ok", seen={}) == "ok" and ops3 and ops3[0]["kind"] == "merge_ok" and cards3, "#3553 the merge_ok kind is back (the Dot route for merge OK replaces #3114/#3125): card + op"
assert DR3.request("q-dr301", "A", "Which button?", "r301", post=lambda w, t, **k: 1, queue=ops3.append, kind="keep_question", options=["a", "b"]) == "ok" and ops3[-1]["options"] == ["a", "b"]
assert DR3.request("q-dr302", "B", "x", kind="merge_ok") == "refused" and DR3.request("q-dr303", "A", "x", kind="nonsense") == "refused", "plain kind is class A; unknown kind refused"
br, out, H = mkc(); assert br.outbox({"by": "inspector", "op": "approval_expect", "key": "q-op-kind", "cls": "A", "kind": "keep_question", "options": ["yes please", "no thanks"], "text": "t"}) == "queued"
assert code_for(out, "answer q-op-kind option 1: yes please") and code_for(out, "answer q-op-kind option 2: no thanks"), "the inspector's op carries kind and options"
# KEEP question: one code per option; the first used counts, the other options' codes die with the question
br, out, H = mkc(); assert br.approvals.expect("q-keep-2", "A", kind="keep_question", options=["small", "big"])
c1, c2 = code_for(out, "answer q-keep-2 option 1: small"), code_for(out, "answer q-keep-2 option 2: big"); assert c1 and c2 and c1 != c2
br.handle(line(c1, "yes, answer q-keep-2 option 2: big")); assert not counted(out) and refused(H, "action"), "a code only approves its own option"
br.handle(line(c2, "yes, answer q-keep-2 option 2: big", ts="9.2")); assert len(counted(out)) == 1 and "Approved action: answer q-keep-2 option 2: big" in counted(out)[0][1]
br.handle(line(c1, "yes, answer q-keep-2 option 1: small", ts="9.3")); assert len(counted(out)) == 1 and refused(H, "closed"), "a second option never counts"
assert not br.approvals.expect("q-keep-3", "A", kind="keep_question", options=["a"] * 5) and not br.approvals.expect("q-keep-4", "A", kind="keep_question", options=['say "hi"', "b"]) and not br.approvals.expect("q-keep-5", "A", kind="keep_question", options=["token xoxb-123456789012-abcdefghijkl", "b"]), "bad options refused"
assert not br.approvals.expect("q-keep-6", "A", kind="design_override", ref="r6", options=["a", "b"]), "options only for a keep_question"
# #2918 a plain relayed yes to a question with several options names no option: refused, ONE line to the inspector; the code route still works; one option still counts
br, out, H = mkc(); assert br.approvals.expect("q-multi-1", "A", kind="keep_question", options=["small", "big"]); n0 = len(out.sent)
br.handle(msg('ROY APPROVE q-multi-1 "yes"', ts="9.1")); assert not counted(out), "#2918 a plain yes to several options does not count"
lines = [x for x in held(br) if "DOT APPROVAL DOES NOT COUNT" in x[1]]; assert len(lines) == 1 and lines[0][0] == "inspector" and "q-multi-1" in lines[0][1] and "code" in lines[0][1] and "one option" in lines[0][1], "#2918 the inspector gets one line: use the code for one option"
assert any(e["action"] == "dot_approve" and e["result"] == "refused" and "several options" in e["why"] for e in audit(H)) and br.approvals.s["q-multi-1"]["state"] == "waiting", "#2918 audited, the question stays open"
br.handle(line(code_for(out, "answer q-multi-1 option 2: big"), "yes, answer q-multi-1 option 2: big", ts="9.2")); assert len(counted(out)) == 1, "#2918 the code route still counts"
br, out, H = mkc(); assert br.approvals.expect("q-one-1", "A", kind="keep_question", action="start the small button"); br.handle(msg('ROY APPROVE q-one-1 "yes"')); assert len(counted(out)) == 1, "#2918 a one-option question still counts from a plain yes"
# #3018 old records (no `options` key) and multi-choice questions registered without --option: a plain yes never counts
def old_rec(br, key, kind="", codes=0):      # a record written before #2918: no "options" key (what a stored state file still holds)
    rec = {"cls": "A", "state": "waiting", "card": None, "owner_ok": True, "dot_ok": False, "at": now[0], "quote": "", "ref": "", "kind": kind}
    if codes: rec["codes"] = [{"h": f"{i:064d}", "action": f"answer {key} option {i}", "exp": now[0] + 1800, "used": False} for i in range(1, codes + 1)]
    br.approvals.s[key] = rec
def plain(br, key, ts="9.1"): br.handle(msg(f'ROY APPROVE {key} "yes"', ts=ts))
for n in (2, 3):      # no options key and several codes
    br, out, H = mkc(); old_rec(br, "q-old-multi", "keep_question", codes=n); plain(br, "q-old-multi")
    assert not counted(out) and br.approvals.s["q-old-multi"]["state"] == "waiting", f"#3018 no options key and {n} codes: a plain yes does not count"
    assert any(e["action"] == "dot_approve" and e["result"] == "refused" for e in audit(H)) and any("DOES NOT COUNT" in x[1] and "q-old-multi" in x[1] for x in held(br)), "#3018 audited, the inspector is told"
br, out, H = mkc(); old_rec(br, "q-old-multi", "", codes=2); plain(br, "q-old-multi"); assert not counted(out), "#3018 no options key and 2 codes, any kind: refused"
br, out, H = mkc(); old_rec(br, "q-old-one", "design_override", codes=1); plain(br, "q-old-one"); assert len(counted(out)) == 1, "#3018 an old single-action record (no key, one code) still counts"
br, out, H = mkc(); old_rec(br, "q-old-none"); plain(br, "q-old-none"); assert len(counted(out)) == 1, "#3018 an old plain question (no key, no codes, not keep_question) still counts as today"
br, out, H = mkc(); old_rec(br, "q-old-keep0", "keep_question"); plain(br, "q-old-keep0"); assert not counted(out), "#3018 a keep_question with no options key never counts a plain yes, codes never issued"
br, out, H = mkc(); old_rec(br, "q-old-keep1", "keep_question", codes=1); plain(br, "q-old-keep1"); assert not counted(out), "#3018 a keep_question with no options key never counts a plain yes, even with one code"
br, out, H = mkc(); old_rec(br, "q-old-closed", "keep_question", codes=2); assert br.approvals.close("q-old-closed"); plain(br, "q-old-closed"); assert not counted(out), "#3018 a closed old keep_question never counts"
# a multi-choice question registered without --option (stored as an empty list, no action, no codes)
br, out, H = mkc(); assert br.approvals.expect("q-nopt-1", "A", text="Which button?", kind="keep_question"); assert br.approvals.s["q-nopt-1"]["options"] == []; plain(br, "q-nopt-1")
assert not counted(out) and br.approvals.s["q-nopt-1"]["state"] == "waiting", "#3018 a keep_question without --option (empty list) does not count a plain yes"
br, out, H = mkc(); assert br.outbox({"by": "inspector", "op": "approval_expect", "key": "q-nopt-2", "cls": "A", "kind": "keep_question", "text": "t"}) == "queued"; plain(br, "q-nopt-2"); assert not counted(out), "#3018 same through the inspector op"
br, out, H = mkc(); assert br.approvals.expect("q-nopt-3", "A", text="Which button?", kind="keep_question", action="start the small button"); plain(br, "q-nopt-3"); assert len(counted(out)) == 1, "#3018 a single-action keep_question still counts"
br, out, H = mkc(); assert br.approvals.expect("q-nopt-4", "A", text="Merge?", kind="design_override", action="override notice d-1"); plain(br, "q-nopt-4"); assert len(counted(out)) == 1, "#3018 other kinds with an action still count"
# hard-stop kinds: as class A refused with ONE line to the dot channel, no code, audited; as class B (#3553) registered with no code: a plain dot yes counts only with his console yes
for hk in ("secret", "key", "login", "money", "delete", "permission", "settings"):
    br, out, H = mkc(); n0 = len(out.posted)
    assert not br.approvals.expect(f"q-hard-{hk}-A", "A", text="t", action="do it now", kind=hk) and f"q-hard-{hk}-A" not in br.approvals.s, hk
    assert len(out.posted) == n0 + 1 and out.posted[-1][0] == DCH and "script or the console" in out.posted[-1][1] and hk in out.posted[-1][1], f"{hk}: one refusal line to the dot"
    assert code_of(out) is None and not owner_posts(out) and refused(H, "hard stop"), f"{hk}: no code, refused and logged"
    br, out, H = mkc(); assert br.approvals.expect(f"q-hard-{hk}-B", "B", text="t", action="do it now", kind=hk), hk
    assert code_of(out) is None and not owner_posts(out), f"{hk}: class B gets no code"
    br.handle(line("ABCDEFGH", "yes, do it now")); assert not counted(out), f"{hk}: no code relay approves it"
    br.handle(msg(f'ROY APPROVE q-hard-{hk}-B "yes"', ts="9.7")); assert not counted(out), f"{hk}: the plain dot yes alone never counts"
    assert br.approvals.owner_tap(f"q-hard-{hk}-B", "console", "yes") and len(counted(out)) == 1, f"{hk}: counts with his console yes"
br, out, H = mkc(); assert not br.approvals.expect("q-unk-1", "A", action="x y", kind="nonsense") and "script or the console" not in out.posted[-1][1] and refused(H, "unknown kind"), "an unknown kind is refused too"
# the bridge itself never opens a gate or writes an owner_q record
src2 = (HERE / "dot_approve.py").read_text(encoding="utf-8"); assert "import owner_q" not in src2 and "record_answer" not in src2 and "chat_answer_body" not in src2, "the route only tells the inspector"

# ---- #2197 dry-run walkthrough (test chat, test key, fakes only; nothing real): one merge-OK and one KEEP question approved from the dot ----
def walk():
    br, out, H = mkc(); L = []
    def say(who, t): L.append(f"{who}: {t}")
    br.approvals.expect("q-walk-merge", "A", text="Override notice? Recommended: yes. It only changes a test.", ref="pr-2197-abc1234", action=PR_ACT, kind="design_override")
    say("FACTORY -> private owner channel", owner_posts(out)[-1].replace("\n", " | "))
    cm = code_for(out, PR_ACT); say("OWNER -> dot chat", f"{cm} yes, {PR_ACT}"); br.handle(line(cm, f"yes, {PR_ACT}"))
    say("BRIDGE -> inspector", counted(out)[-1][1].split("\n")[-1][:230])
    br.approvals.expect("q-walk-keep", "A", text="Which start screen? Recommended: the big button.", kind="keep_question", options=["small button", "big button"])
    say("FACTORY -> private owner channel", owner_posts(out)[-1].replace("\n", " | "))
    ck = code_for(out, "answer q-walk-keep option 2: big button"); say("OWNER -> dot chat", f"{ck} yes, answer q-walk-keep option 2: big button"); br.handle(line(ck, "yes, answer q-walk-keep option 2: big button", ts="9.2"))
    say("BRIDGE -> inspector", counted(out)[-1][1].split("\n")[-1][:230])
    br.handle(line(ck, "yes, answer q-walk-keep option 2: big button", ts="9.3")); say("OWNER reuses the code", "refused: " + [e for e in audit(H) if e["result"] == "refused"][-1]["why"].split(" (")[0])
    for k in ("money", "settings"):
        br.approvals.expect(f"q-walk-{k}", "A", kind=k); say(f"FACTORY -> dot ({k} card)", out.posted[-1][1])
    say("AUDIT", f"{len([e for e in audit(H) if e['action'] == 'dot_code'])} dot_code lines, none holds a code")
    return L
W = walk(); assert any("approved q-walk" in l or "DOT APPROVAL COUNTS" in l for l in W) and len(W) == 10, W
if os.environ.get("WALK"): print("\n".join(W))
H = H_OLD
# ---- every step audited; texts with secrets refused ----
steps = {e["action"] for e in audit(H)}; assert {"dot_approve", "dot_confirm", "dot_approval"} <= steps, steps      # #3553 no owner_card_reaction: a hard stop has no thumbs-up card any more
print("test_dot_approve: OK")
