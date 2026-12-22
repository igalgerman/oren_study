"""#2010 two dedicated dot channels: factory-to-dot (owner and factory ask the dot) and factory-from-dot (the dot asks and reports to the owner and the factory).
The names live in ONE value (slack_allow.json "dot"); nothing else names a dot channel. Fakes only: fake ids, no token, dummy kid name.
Run: python3 tools/runner/test_slack_dot_channels.py"""
import importlib.util, json, os, subprocess, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-dotch-")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import slack_bridge as B, slack_io as IO, slack_threads as T, slack_fakes as E

TO, FROM = "CTODOT01", "CFROMDOT1"
# ---- the names: one config value, the right two channels, the old ones gone from the dot allow-list ----
a = T.allow(); d = a["dot"]
assert (d["to_channel"], d["from_channel"]) == ("factory-to-dot", "factory-from-dot") and T.dot_channels() == ("factory-to-dot", "factory-from-dot"), "names in ONE config value"
assert "factory-dot" not in a["read"] + a["post"], "the old single dot channel is gone from the allow-lists"
assert set(a["read"]) >= {"factory-to-dot", "factory-from-dot"} and set(a["post"]) >= {"factory-to-dot", "factory-from-dot"}
for old in ("oren-tasks", "oren-questions", "factory-tasks"):
    assert old not in a["read"] + a["post"] and "tasks" not in B.ALLOWED_TOPICS, f"{old} is not a dot channel any more"
assert json.loads((HERE / "tiers.json").read_text(encoding="utf-8"))["dot_task_channel"] == "factory-to-dot", "dot tasks go to the to-dot channel"
src = "".join(p.read_text(encoding="utf-8") for p in HERE.glob("*.py") if not p.name.startswith("test_"))
assert "oren-tasks" not in src and "oren-questions" not in src, "no oren- channel names in the tools"

# ---- the bridge, wired like the live process, with both channel ids ----
def wired():
    hc, flags, slack = [], [], E.FakeSlack()
    def send(role, text): hc.append((role, text)); return 0
    conf = B.Conf("xoxb-fake", "xapp-fake", E.OWNER, "CMAIN", E.ROY, E.ROY, E.BOT, TO, FROM)
    br = IO.make_bridge(conf, send=send, msgs=slack, topics=E.FakeTopics(), st={}, names=E.NAMES, home=tempfile.mkdtemp(prefix="dotch-"))
    br.flag = flags.append; flags.clear(); return br, hc, slack, flags
br, hc, slack, flags = wired()
# #5224 no private bot_id file: the dot link takes our own user id from auth.test (nobody has to type it)
_c = B.Conf("xoxb-fake", "xapp-fake", E.OWNER, "CMAIN", E.ROY, E.ROY, "", TO, FROM)
_mk = lambda auth: IO.make_bridge(_c, send=lambda r, t: 0, msgs=E.FakeSlack(), topics=E.FakeTopics(), st={}, names=E.NAMES, home=tempfile.mkdtemp(prefix="dotch-"), auth=auth)
_b = _mk(lambda: {"user_id": E.BOT, "bot_id": "B0BOT"}); assert _b.dot is not None and _b.dot.bot_id == E.BOT and _b.bot_id == E.BOT
_f0, IO._flag = IO._flag, lambda w: None
assert _mk(lambda: {}).dot is None, "auth.test says nothing: still no dot link"
IO._flag = _f0
assert br.dot_channel == TO and br.dot_from_channel == FROM, "both ids reach the bridge"
assert br.roy_channels() == {TO, FROM}, "the dot's requests count ONLY in the two dot channels (not the owner channel, questions or tasks)"

# 1 owner post in to-dot reaches the factory (the inspector), as quoted data
br.handle(E.EV(E.OWNER, "dot, how is the build?", channel=TO, ts="1.1"))
assert any(r == "inspector" and "how is the build" in t for r, t in hc), "owner post in factory-to-dot reaches the inspector"

# 2 the factory posts to the dot in to-dot; the dot's ROY ACK (top-level, from-dot) closes the ack
rid = br.factory.create("check", "is the page up", "inspector"); posted = [p for p in slack.posts if p[1].startswith("FACTORY TASK")]
assert posted and posted[-1][0] == TO and posted[-1][2] is None, f"the factory's task is posted top-level in factory-to-dot (posts {slack.posts})"
dot_post = lambda text, ch, ts: E.EV(E.ROY, text, channel=ch, ts=ts, bot_id="B0ROY", subtype="bot_message")
br.handle(dot_post(f"ROY ACK {rid}", FROM, "2.1")); assert br.factory.acks[rid]["state"] == "acked", "ROY ACK from factory-from-dot counts"
br.handle(dot_post(f"ROY RESULT {rid} page is up", FROM, "2.2")); assert not any(t["id"] == rid for t in br.factory.open_tasks()), "ROY RESULT from factory-from-dot counts"
rid2 = br.factory.create("check", "second", "inspector"); br.handle(dot_post(f"ROY ACK {rid2}", TO, "2.3")); assert br.factory.acks[rid2]["state"] == "acked", "an ACK in the to-dot thread channel still counts"
rid3 = br.factory.create("check", "third", "inspector"); br.handle(dot_post(f"ROY ACK {rid3}", "CELSEWHERE", "2.4")); assert br.factory.acks[rid3]["state"] != "acked", "another channel does not"

# 3 the dot asks the factory in from-dot: reaches the inspector, answer goes in that thread; elsewhere it is ignored
hc.clear(); br.handle(E.REQ("req-1", "is the build green?", "3.1", channel=FROM))
assert any("is the build green" in t for _, t in hc), "ROY REQUEST in factory-from-dot reaches the inspector"
for ch in ("CMAIN", "CQ", "CTASKS"):
    hc.clear(); br.handle(E.REQ("req-x" + ch, "hello", "3.2", channel=ch)); assert not any("hello" in t for _, t in hc), f"a dot request in {ch} is not read"

# 4 a for-dot issue is one thread in factory-to-dot; the dot's reply there reaches the inspector
n0 = len(slack.posts); br.tasks.open_task(7, ["for-dot"], "summarize"); assert slack.posts[n0][0] == TO and slack.posts[n0][2] is None, "task thread in factory-to-dot"

# 5 without the from-dot id the link still works and says so
conf = B.Conf("xoxb-fake", "xapp-fake", E.OWNER, "CMAIN", E.ROY, E.ROY, E.BOT, TO)
fl = []; f0 = IO._flag; IO._flag = fl.append; IO.make_bridge(conf, send=lambda r, t: 0, msgs=E.FakeSlack(), topics=E.FakeTopics(), st={}, names=E.NAMES, home=tempfile.mkdtemp(prefix="dotch-")); IO._flag = f0
assert "dot:from-channel-missing" in fl, "a missing from-dot id is flagged"

# ---- the owner script: --check changes nothing, an unknown flag exits 2 before any change ----
S = HERE.parent / "owner_scripts" / "2010_slack_dot_channels.py"
spec = importlib.util.spec_from_file_location("s2010", S); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
home = Path(tempfile.mkdtemp(prefix="oh-")); sd = home / "slack"; sd.mkdir()
for n, v in (("bot_token", "xoxb-fake"), ("owner_id", "U0OWNER01"), ("dot_id", "U0DOT0001"), ("bot_id", "U0BOT0001")): (sd / n).write_text(v + "\n")
(sd / "dot_channel").write_text("COLDSINGLE\n")      # the old single dot channel id: must not count as factory-to-dot
before = sorted(p.name for p in sd.iterdir())
class Api:
    def __init__(s): s.calls = []
    def __call__(s, method, **kw): s.calls.append((method, kw)); return {"ok": True, "channel": {"id": "C" + kw.get("name", "x").upper().replace("-", "")[:8]}, "channels": []}
api = Api(); assert m.main(check=True, d=sd, api=api) == 0 and sorted(p.name for p in sd.iterdir()) == before and (sd / "dot_channel").read_text().strip() == "COLDSINGLE" and not [c for c in api.calls if c[0] != "conversations.list"], "--check creates and writes nothing (it only reads the channel list)"
api = Api(); assert m.main(d=sd, api=api) == 0
made = [kw["name"] for meth, kw in api.calls if meth == "conversations.create"]; assert made == ["factory-to-dot", "factory-from-dot"] and all(kw.get("is_private") for meth, kw in api.calls if meth == "conversations.create"), "both channels created (private)"
inv = {u for meth, kw in api.calls if meth == "conversations.invite" for u in kw["users"].split(",")}; assert {"U0OWNER01", "U0DOT0001"} <= inv, "owner and the dot are invited (the bot creates, so it is a member)"
assert (sd / "dot_channel").read_text().strip() and (sd / "dot_from_channel").read_text().strip(), "both channel ids are saved in the private folder"
assert list(home.glob("slack.bak-*")) and (list(home.glob("slack.bak-*"))[0] / "dot_channel").read_text().strip() == "COLDSINGLE", "backup made first (keeps the old id)"
class Api2(Api):      # Slack now lists the two channels
    def __call__(s, method, **kw):
        r = super().__call__(method, **kw)
        if method == "conversations.list": r["channels"] = [{"name": n, "id": (sd / f).read_text().strip()} for n, f in (("factory-to-dot", "dot_channel"), ("factory-from-dot", "dot_from_channel"))]
        return r
api = Api2(); assert m.main(d=sd, api=api) == 0 and not [c for c in api.calls if c[0] != "conversations.list"], "a second run changes nothing"
assert subprocess.run([sys.executable, str(S), "--nope"], capture_output=True).returncode == 2, "an unknown flag stops with exit 2"

import dot_factory as DF
assert "#factory-to-dot" in DF.DOT_PROMPT and "#factory-from-dot" in DF.DOT_PROMPT and "{TO}" not in DF.DOT_PROMPT, "the dot prompt names both channels (from the config value)"
print("ok test_slack_dot_channels")
