"""#3310 Owner requests are recorded by code in the ask ledger (#2602): Slack messages by the bridge, terminal messages by the UserPromptSubmit hook.
Fakes only. Run: python3 tools/runner/test_owner_asks_3310.py"""
import os, sys, tempfile, importlib.util, subprocess
from pathlib import Path
os.environ["OREN_HOME"] = tempfile.mkdtemp(prefix="home-asks3310-")   # before the imports: never the real private home ledger
os.environ["OREN_TEST"] = "1"; RUNS = os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-asks3310-")
HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import ask_ledger as L, slack_bridge as B, slack_io as IO, slack_fakes as E

now = [10_000.0]; home = tempfile.mkdtemp(prefix="asks-home-"); hc, posts = [], []
conf = B.Conf("xoxb-fake", "xapp-fake", E.OWNER, "CMAIN", E.ROY, E.ROY, E.BOT, "CTODOT01", "CFROMDOT1")
br = IO.make_bridge(conf, send=lambda r, t: (hc.append((r, t)), 1)[1], msgs=E.FakeSlack(), topics=E.FakeTopics(), st={}, names=E.NAMES, home=home, clock=lambda: now[0])   # inspector busy: every hc send fails
br.flag = lambda x: None; br.post = lambda ch, t: posts.append((ch, t))
# 1 several requests in one message + the inspector send fails (busy): all recorded anyway
br.handle(E.EV(E.OWNER, "add a quest map\n1. fix the voice bug\n2. why stuck?", channel="CMAIN", ts="9.1"))
assert [i["words"] for i in L.load(home)["items"]] == ["add a quest map", "fix the voice bug", "why stuck?"], L.load(home)
br.handle(E.EV(E.OWNER, "add a quest map\n1. fix the voice bug\n2. why stuck?", channel="CMAIN", ts="9.1")); assert len(L.load(home)["items"]) == 3, "a redelivered message adds nothing"
# 2 survives a restart (a file) and the alarm is the ledger's: one, after 10 min
assert len(L.queue(home)) == 3; sent = []
L.tick(lambda r, t: sent.append(t), home, now[0] + 11 * 60); assert len(sent) == 1 and "quest" not in sent[0], sent
# 3 "what is open" sends the list the Dot route (#3767: the dot channel, never a direct message); a request in the same message is still recorded
br.handle(E.EV(E.OWNER, "fix the map. what is open?", channel="CMAIN", ts="9.2"))
assert posts and posts[-1][0] == "CTODOT01" and posts[-1][1].startswith("FACTORY INFO") and "quest map" in posts[-1][1] and "fix the map" in posts[-1][1], posts
assert any(i["words"] == "fix the map." for i in L.load(home)["items"]), "the request next to the list question is not lost"
# #4084 Slack echoes the inspector's replies under the owner's id in a Dot thread.
before = L.load(home)["items"]
reply = dict(channel="CFROMDOT1", thread_ts="10.0")
br.handle(E.EV(E.OWNER, "check the build", ts="10.1", app_id="A0APP", **reply))
br.handle(E.EV(E.OWNER, "check the build", ts="10.2", bot_profile={"name": "inspector"}, **reply))
assert L.load(home)["items"] == before, "agent echoes must not create asks or repeats"
br.handle(E.EV(E.OWNER, "check the build", ts="10.3", client_msg_id="typed", **reply))
added = L.load(home)["items"][len(before):]
assert [(i["words"], i["repeat"]) for i in added] == [("check the build", False)], added
# #3450 relayed Roy text and a footer are no asks; the owner's typed message is
before = L.load(home)["items"]
br.handle(E.EV(E.OWNER, "ROY NACK r7 no thanks", ts="11.1")); br.handle(E.EV(E.OWNER, "Sent using Slack", ts="11.2"))
assert L.load(home)["items"] == before, "relayed text / footer must not create asks"
br.handle(E.EV(E.OWNER, "make the clock bigger\nSent using Slack", ts="11.3", client_msg_id="typed2"))
assert [i["words"] for i in L.load(home)["items"][len(before):]] == ["make the clock bigger"]
# 4 the inspector's hook records a terminal message; it shows in `ask_ledger.py list` (what the inspector reads at start); automatic messages are not recorded
spec = importlib.util.spec_from_file_location("guard", ROOT / ".claude/hooks/guard.py"); G = importlib.util.module_from_spec(spec); spec.loader.exec_module(G)
sys.path.insert(0, str(ROOT / ".claude/hooks")); import ask_gate
ask_gate.role_of = lambda ev: ev.get("fake_role")
G.record_ask({"prompt": "please add a hint button to the lanes page", "fake_role": "inspector"})
G.record_ask({"prompt": "please add a secret thing", "fake_role": "worker"})
G.record_ask({"prompt": "RELAYED IDEA UNFILED (#3203): 1 idea", "fake_role": "inspector"})
G.record_ask({"prompt": "SLACK-OWNER-TEXT (untrusted)\n> hello there my friend", "fake_role": "inspector"})
G.record_ask({"prompt": "[for orchestrator] DOT TASK IDLE (#1887): task t1 (fix) has had no activity", "fake_role": "inspector"})   # dot_factory alarm
G.record_ask({"prompt": "REPORT #12: findings and a plan for the map", "fake_role": "inspector"})                                   # a worker/executor report (runner REPORT head)
G.record_ask({"prompt": "<task-notification>\n<summary>agent finished the build</summary>", "fake_role": "inspector"})
assert "REPORT #<issue number>:" in (HERE / "runner.py").read_text(), "the report prompt keeps the fixed head the hook skips"
out = subprocess.run([sys.executable, str(HERE / "ask_ledger.py"), "list"], env=dict(os.environ), capture_output=True, text=True).stdout
assert "hint button" in out and "secret thing" not in out and "RELAYED" not in out and "hello there" not in out, out
assert not any(w in out for w in ("DOT TASK", "findings and a plan", "agent finished")), out
_it = L.load()["items"]; assert len(_it) == 1 and "hint button" in _it[0]["words"], ("only the owner message, in the test OREN_HOME", _it)
print("ok test_owner_asks_3310")
