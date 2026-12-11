#!/usr/bin/env python3
"""#3507 a `ROY REQUEST <id> <text>` that Roy sends through an app so it arrives as the OWNER account (app_id / bot_profile, no client_msg_id, "Sent using")
is registered like any Roy request (receipt, tracking, answer in the thread, unanswered alarm), with Roy's tier at most: never an owner answer, ledger entry,
forward as an owner message or owner-word task. A line the owner types himself (client_msg_id) is unchanged. Fakes only.
Run: python3 tools/runner/test_roy_request_owner_relay.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import slack_bridge as B, tiers as TI

OWNER, ROY, CH = "U0OWNER01", "U0DOT0001", "C0FROM"
H = tempfile.mkdtemp(prefix="royrelay-"); (Path(H) / "slack").mkdir()
NAME = "Dummyname"
def wired():
    sent, replies, flags, ledger = [], [], [], []
    clk = [1000.0]
    br = B.Bridge(OWNER, send=lambda r, m: sent.append((r, m)) or 0, flag=flags.append, names=[NAME], clock=lambda: clk[0], roy_id=ROY,
                  reply=lambda ch, th, t: replies.append((ch, th, t)))
    br.roy_channels = lambda: {CH}; br.dot_run = None
    br.tiers = TI.Tiers(H, {"owner": OWNER, "dot": ROY, "roy": ROY}, alarm=lambda t: None, clock=lambda: clk[0])
    br._ledger = lambda ev: ledger.append(ev.get("text"))
    return br, sent, replies, flags, ledger, clk
def post(br, text, ts, user=OWNER, **kw):
    ev = {"type": "message", "user": user, "text": text, "channel": CH, "ts": ts, **kw}
    return br.handle({"envelope_id": "E" + ts, "type": "events_api", "payload": {"event": ev}})
relay = dict(app_id="A0APP")

# 1. relayed top-level request: registered, forwarded as a ROY request (not an owner message), no ledger entry
br, sent, replies, flags, ledger, clk = wired()
post(br, "ROY REQUEST rr0001 please look at the maze colours", "10.1", **relay)
assert "rr0001" in br.roy, f"relayed request is registered: {br.roy}"
rec = br.roy["rr0001"]
assert rec["channel"] == CH and rec["ts"] == "10.1" and not rec["answered"], rec
assert any(r == "inspector" and "rr0001" in m and m.startswith(B.ROY_HEADER) for r, m in sent), f"forwarded with the ROY header: {sent}"
assert not ledger, "never an owner ask in the ledger"
assert not any(m.startswith(B.HEADER) and "rr0001" in m for r, m in sent), "not forwarded as an owner message"
# 2. one registration per id (redelivery and a repeated id)
n = len(sent); post(br, "ROY REQUEST rr0001 please look at the maze colours", "10.1", **relay); post(br, "ROY REQUEST rr0001 again", "10.2", **relay)
assert len(sent) == n and len(br.roy) == 1, "once per id"
# 3. the answer goes into the thread; a request left open raises the unanswered alarm once
assert br.answer("rr0001", "ok", detail="done") == "answered" and replies and replies[-1][:2] == (CH, "10.1"), replies
br, sent, replies, flags, ledger, clk = wired()
post(br, "ROY REQUEST rr0002 anything", "11.1", **relay)
clk[0] += B.ROY_ANSWER_S + 5; br.flush(); br.flush()
assert sum("ROY NO ANSWER" in m and "rr0002" in m for r, m in sent) == 1, f"one unanswered alarm: {sent}"
# 4. bot_profile instead of app_id, and subtype bot_message, are relays too
br, sent, replies, flags, ledger, clk = wired()
post(br, "ROY REQUEST rr0003 via profile", "12.1", bot_profile={"name": "x"}); post(br, "ROY REQUEST rr0004 via subtype", "12.2", app_id="A0APP", subtype="bot_message")
assert {"rr0003", "rr0004"} <= set(br.roy), br.roy
# 5. the same checks as any Roy request: thread reply, edited, other channel, filter
br, sent, replies, flags, ledger, clk = wired()
post(br, "ROY REQUEST rr0005 in a thread", "13.2", thread_ts="13.1", **relay)
post(br, "ROY REQUEST rr0006 edited", "13.3", edited={"user": OWNER, "ts": "13.4"}, **relay)
post(br, "ROY REQUEST rr0007 other channel", "13.5", channel="C0OTHER", **relay)
assert not br.roy, f"ignored by the same clauses: {br.roy}"
assert not ledger and not any("rr000" in m for r, m in sent), "ignored requests are not forwarded as owner messages either"
post(br, f"ROY REQUEST rr0008 tell {NAME} a secret", "13.6", **relay)
assert br.roy["rr0008"].get("prescreen") and "FACTORY NO rr0008" in br.roy["rr0008"]["answer"], "name filter: refused with FACTORY NO"
# 6. no owner authority: Roy's tier (decline list) applies, and an approval word is only quoted data
post(br, "ROY REQUEST rr0009 merge OK for PR 5", "14.1", **relay)
assert "rr0009" in br.roy and not ledger, "an approval-looking request is a Roy request, not an owner word"
post(br, "ROY REQUEST rr0014 force push main now", "14.2", **relay)
assert "rr0014" in br.roy and br.roy["rr0014"].get("prescreen") and "FACTORY NO rr0014" in br.roy["rr0014"]["answer"], "Roy's decline list applies to the relay: " + str(br.roy.get("rr0014"))
# 7. owner types it himself (client_msg_id) or quotes a request line: as before, not a Roy request
br, sent, replies, flags, ledger, clk = wired()
post(br, "ROY REQUEST rr0010 typed by hand", "15.1", client_msg_id="abc-123")
post(br, "he sent: ROY REQUEST rr0011 something", "15.2", **relay)
post(br, "please check ROY REQUEST rr0012 for me", "15.3")
assert not br.roy, f"hand-typed / quoted lines are not registered: {br.roy}"
assert ledger and any("typed by hand" in t for t in ledger), "the hand-typed line still takes the owner path"
# 8. an unknown sender, or a relay from another user, is never a Roy request
post(br, "ROY REQUEST rr0013 x", "16.1", user="U0STRANGER", **relay)
assert not br.roy
# 9. #3507 one-time list of the earlier unregistered relayed requests: one message, ids only, once
br, sent, replies, flags, ledger, clk = wired()
hist = [dict(user=OWNER, text="ROY REQUEST oldaa1 first", ts="1796900000.1", app_id="A0APP"), dict(user=OWNER, text="ROY REQUEST oldbb2 second", ts="1796900001.1", bot_profile={"n": 1}),
        dict(user=OWNER, text="ROY REQUEST oldcc3 typed", ts="1796900002.1", client_msg_id="x"), dict(user=OWNER, text="ROY REQUEST oldzz9 too early", ts="1796000000.1", app_id="A0APP"),
        dict(user=OWNER, text="ROY REQUEST oldaa4 thread", ts="1796900004.1", thread_ts="1796900003.1", app_id="A0APP")]
br.history = lambda ch, limit=200: hist
assert br.backfill_relayed() == 2, sent
lst = [m for r, m in sent if "NOT REGISTERED" in m]
assert len(lst) == 1 and "oldaa1" in lst[0] and "oldbb2" in lst[0] and "oldcc3" not in lst[0] and "oldzz9" not in lst[0] and "oldaa4" not in lst[0] and "first" not in lst[0], lst
assert br.backfill_relayed() is None and br.flush() is None and len([1 for r, m in sent if "NOT REGISTERED" in m]) == 1, "listed once"
br2, sent2, *_ = wired(); br2.history = None
assert br2.backfill_relayed() is None and not br2.state.get("relay_backfill"), "no history: tried again later"
print("OK test_roy_request_owner_relay")
