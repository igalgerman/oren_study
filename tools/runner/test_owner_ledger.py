"""#3310 Every owner request in chat is recorded by code (a private open item) until it is answered or has an issue number; open items survive a restart,
an alarm names any item open after 1 h, the owner can ask for the list. Fakes only. Run: python3 tools/runner/test_owner_ledger.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-ledger-")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import owner_ledger as L, slack_bridge as B, slack_io as IO, slack_e2e as E

home, now = tempfile.mkdtemp(prefix="ledger-"), [10_000.0]
# 1 several requests in one message -> one item each; chit-chat is not an item
ids = L.add("please fix the map page\n1. add a hint button\n2. why is the lane stuck?\nthanks!", "C1", "1.1", home=home, now=now[0])
assert len(ids) == 3, ids
txt = L.list_text(home=home); assert txt.count("OPEN") == 3 and "hint button" in txt and "thanks" not in txt, txt
assert L.add("please fix the map page\n1. add a hint button\n2. why is the lane stuck?", "C1", "1.1", home=home, now=now[0]) == [], "a redelivered message adds nothing"
# 2 survives a restart (a file, not memory) and the inspector sees it at start
assert len(L.open_items(home=home)) == 3
# 3 closing by issue number or answer
L.close(ids[0], "#3400", home=home); L.close(ids[1], "answered", home=home)
assert [i["id"] for i in L.open_items(home=home)] == [ids[2]]
# 4 alarm after 1 h: once, names the item by id (never the text), none before
sent = []
now[0] += 59 * 60; L.tick(lambda t: sent.append(t) or 0, home=home, now=now[0]); assert not sent
now[0] += 2 * 60; L.tick(lambda t: sent.append(t) or 0, home=home, now=now[0])
assert len(sent) == 1 and ids[2] in sent[0] and "stuck" not in sent[0], sent
L.tick(lambda t: sent.append(t) or 0, home=home, now=now[0] + 5000); assert len(sent) == 1, "one alarm per item"
# 5 bridge wiring: an owner message arriving while the inspector is busy (hc send fails) is still recorded; "what is open" answers the owner at once
home2 = tempfile.mkdtemp(prefix="ledger2-"); hc, posts = [], []
conf = B.Conf("xoxb-fake", "xapp-fake", E.OWNER, "CMAIN", E.ROY, E.ROY, E.BOT, "CTODOT01", "CFROMDOT1")
br = IO.make_bridge(conf, send=lambda r, t: (hc.append((r, t)), 1)[1], msgs=E.FakeSlack(), topics=E.FakeTopics(), st={}, names=E.NAMES, home=home2, clock=lambda: now[0])
br.flag = lambda x: None; br.post = lambda ch, t: posts.append((ch, t))
br.handle(E.EV(E.OWNER, "add a quest map\nand fix the voice bug", channel="CMAIN", ts="9.1"))
assert len(L.open_items(home=home2)) == 2, "recorded although the inspector send failed"
br.handle(E.EV(E.OWNER, "what is open?", channel="CMAIN", ts="9.2"))
assert posts and "quest map" in posts[-1][1] and "voice bug" in posts[-1][1], posts
assert len(L.open_items(home=home2)) == 2, "the list question is not itself an item"
print("ok test_owner_ledger")
