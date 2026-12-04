"""#1887 approval through the dot: ROY APPROVE + FACTORY CONFIRM (class A: merge-OK, T2), hard stops (class B) also need the owner's own 👍. Fakes only.
Run: python3 tools/runner/test_dot_approve.py"""
import os, sys, tempfile, json
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import slack_bridge as B, tiers as TI, dot_approve as DA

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
def counted(out): return [s for s in out.sent if "DOT APPROVAL COUNTS" in s[1]]

# ---- class A: ROY APPROVE -> FACTORY CONFIRM posted -> ROY CONFIRM yes counts, audited with quote and sender=dot-relay ----
br, out, H = mk(); assert br.approvals.expect("q-merge1", "A")
br.handle(msg('ROY APPROVE q-merge1 "yes merge it"'))
assert any(p[0] == DCH and p[1].startswith("FACTORY CONFIRM q-merge1") for p in out.posted), "the confirm question goes to the dot"
assert not counted(out), "an approval alone does not count yet"
now[0] += 60; br.handle(msg('ROY CONFIRM q-merge1 yes "yes it is from me, merge"', ts="9.2"))
c = counted(out); assert len(c) == 1 and "q-merge1" in c[0][1] and "yes it is from me, merge" in c[0][1], "counts once, with the quote"
assert any(e.get("reason", "").find("dot-relay") >= 0 or e["action"] == "dot_approval" for e in audit(H)), "audited"
br.handle(msg('ROY CONFIRM q-merge1 yes "again"', ts="9.3")); assert len(counted(out)) == 1, "counts once"

# ---- refused: other sender, unknown key, wrong id on confirm, a no, no answer in 10 min ----
br, out, H = mk(); br.approvals.expect("q-aaa", "A")
br.handle(msg('ROY APPROVE q-aaa "fake"', user=OTHER)); assert not out.posted, "approval from another user is refused"
br.handle(msg('ROY APPROVE q-zzz "x"', ts="9.2")); assert not out.posted, "unknown question key refused"
br.handle(msg('ROY APPROVE q-aaa ""', ts="9.3")); assert not out.posted, "no quote refused"
br.handle(msg('ROY APPROVE q-aaa "ok go"', ts="9.4")); assert len(out.posted) == 1
br.handle(msg('ROY CONFIRM q-wrong yes "x"', ts="9.5")); assert not counted(out), "wrong id on confirm refused"
br.handle(msg('ROY CONFIRM q-aaa yes "x"', user=OTHER, ts="9.6")); assert not counted(out), "confirm from another sender refused"
br.handle(msg('ROY CONFIRM q-aaa no "not me"', ts="9.7")); assert not counted(out), "a no does not count"
assert any("owner is asked again" in s[1] for s in out.sent), "after a no the owner is asked again"
br, out, H = mk(); br.approvals.expect("q-bbb", "A"); br.handle(msg('ROY APPROVE q-bbb "go"'))
now[0] += 11 * 60; br.approvals.tick(); br.handle(msg('ROY CONFIRM q-bbb yes "late"', ts="9.8"))
assert not counted(out) and any("owner is asked again" in s[1] for s in out.sent), "no answer in 10 min: does not count, owner asked again"

# ---- class B: dot yes alone refused; dot yes + owner 👍 on the card passes, either order ----
br, out, H = mk(); br.approvals.expect("q-hard", "B")
card = [p for p in out.posted if p[0] == ICH]; assert len(card) == 1, "the card for the owner's thumbs-up is posted"
br.handle(msg('ROY APPROVE q-hard "force push ok"')); br.handle(msg('ROY CONFIRM q-hard yes "yes me"', ts="9.2"))
assert not counted(out), "B with only the dot yes is refused"
br.handle(react(OTHER, "card1")); assert not counted(out), "a reaction from another user does not count"
br.handle(react(OWNER, "card1")); assert len(counted(out)) == 1, "B with dot yes + owner reaction passes"
br, out, H = mk(); br.approvals.expect("q-hard", "B"); br.handle(react(OWNER, "card1"))
br.handle(msg('ROY APPROVE q-hard "go"')); br.handle(msg('ROY CONFIRM q-hard yes "me"', ts="9.2")); assert len(counted(out)) == 1, "reaction first also passes"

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
assert DR.request("q-dr001", "A", "Merge PR 7? Recommended: yes.", "pr-7-aa", post=lambda w, t: cardsq.append((w, t)), queue=ops.append) == "ok"
assert cardsq == [("dot-pr-7-aa", "Merge PR 7? Recommended: yes.")] and ops == [{"op": "approval_expect", "key": "q-dr001", "cls": "A", "text": "Merge PR 7? Recommended: yes.", "ref": "pr-7-aa"}]
assert DR.request("bad", "A", "x", post=lambda *a: 1 / 0, queue=lambda i: 1 / 0) == "refused" and DR.request("q-dr002", "C", "x") == "refused" and DR.request("q-dr003", "A", " ") == "refused"
# #1968: scan BEFORE the card (nothing reaches GitHub, nothing queued, log has the kind only); one card per ref; a moved head = a new card
DUMMY = "Dummykid"; logs = []; cq2, ops2, seen = [], [], {}
kw = dict(post=lambda w, t: cq2.append((w, t)), queue=ops2.append, seen=seen, names=[DUMMY], log=logs.append)
assert DR.request("q-dr010", "A", f"Merge PR 8? {DUMMY} asked. Recommended: yes.", "pr-8-aa", **kw) == "blocked" and not cq2 and not ops2 and not seen
assert DR.request("q-dr011", "A", "Merge PR 8? token: abcdef123456 here", "pr-8-aa", **kw) == "blocked" and not cq2 and not ops2
assert len(logs) == 2 and "name" in logs[0] and "secret" in logs[1] and not any(DUMMY in l or "abcdef123456" in l for l in logs), logs
assert DR.request("q-dr012", "A", "Merge PR 8? Recommended: yes.", "pr-8-aa", **kw) == "ok" and len(cq2) == 1
assert DR.request("q-dr013", "A", "Merge PR 8 now, still yes.", "pr-8-aa", **kw) == "ok" and len(cq2) == 1, "second text, same head: no second card"
assert DR.request("q-dr014", "A", "Merge PR 8? Recommended: yes.", "pr-8-bb", **kw) == "ok" and len(cq2) == 2 and cq2[1][0] == "dot-pr-8-bb", "moved head: one new card"
# #1968 review: the real _names() path (names=None) sees the KID_NAME secret (dummy JSON) and blocks
os.environ["KID_NAME"] = json.dumps({"he": "דמיקיד", "he_nikud": "דָּמִיקִיד", "en": "Dummykid"}); os.environ["PRIVATE_NAMES_FILE"] = os.path.join(tempfile.mkdtemp(), "none.txt")
cq3, ops3, logs3 = [], [], []
assert DR.request("q-dr020", "A", "Merge PR 9? Dummykid wants it.", "pr-9-aa", post=lambda w, t: cq3.append(w), queue=ops3.append, seen={}, log=logs3.append) == "blocked" and not cq3 and not ops3 and logs3 == ["blocked key=q-dr020 kind=name"], logs3
del os.environ["KID_NAME"]
src = (HERE / "dot_request.py").read_text(encoding="utf-8"); assert "gate" not in src.split('"""')[2], "dot_request opens no gate"

# ---- every step audited; texts with secrets refused ----
steps = {e["action"] for e in audit(H)}; assert {"dot_approve", "dot_confirm", "owner_card_reaction"} <= steps, steps
# ---- owner script: adds the dot exception text; --check changes nothing; unknown flag exit 2; never run by an agent here (temp root only) ----
import importlib.util, subprocess
spec = importlib.util.spec_from_file_location("s1887", HERE.parent / "owner_scripts" / "1887_dot_approval.py")
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
root = Path(tempfile.mkdtemp()); (root / "CLAUDE.md").write_text("# rules\n", encoding="utf-8"); os.environ["OREN_HOME"] = tempfile.mkdtemp()
assert S.main(check=True, root=root) == 0 and (root / "CLAUDE.md").read_text() == "# rules\n"
assert S.main(root=root) == 0 and S.MARK in (root / "CLAUDE.md").read_text() and "ROY APPROVE" in (root / "CLAUDE.md").read_text()
once = (root / "CLAUDE.md").read_text(); assert S.main(root=root) == 0 and (root / "CLAUDE.md").read_text() == once
assert subprocess.run([sys.executable, str(HERE.parent / "owner_scripts" / "1887_dot_approval.py"), "--nope"], capture_output=True).returncode == 2
print("test_dot_approve: OK")
