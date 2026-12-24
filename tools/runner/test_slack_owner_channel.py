"""#2084 ONE private channel factory-owner for the owner only. #3767 (owner order 12 Dec: the owner is not on Slack): owner-ask goes the Dot route (top-level in the dot channel, no mention, read back FOUND), nothing in the owner channel or a public channel; news is refused (#5270);
the owner script creates it private with exactly the owner and the bot; a missing scope gives the script path, not a crash. Fakes only (fake ids, no token, dummy kid name).
Run: python3 tools/runner/test_slack_owner_channel.py"""
import importlib.util, os, subprocess, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-ownch-")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import slack_bridge as B, slack_io as IO, slack_fakes as E

OWN, FROM, DOTC = "COWNER01", "CFROMDOT1", "CTODOT01"
PUBLIC = {"Cnews", "Calarms", "Creports", "Cmerges", "Ctodo", "Cquestions", "Cinspector", "Corchestrator", "CMAIN"}

def wired(owner_channel=OWN):
    hc, flags, slack, log = [], [], E.FakeSlack(), []
    conf = B.Conf("xoxb-fake", "xapp-fake", E.OWNER, "CMAIN", E.ROY, E.ROY, E.BOT, DOTC, FROM, owner_channel)
    br = IO.make_bridge(conf, send=lambda r, t: hc.append((r, t)) or 0, msgs=slack, topics=E.FakeTopics(), st={}, names=E.NAMES, home=tempfile.mkdtemp(prefix="ownch-"))
    br.flag = flags.append; flags.clear(); br.outlog = log.append
    store = {}
    orig = slack.post
    def post(ch, text, thread_ts=None): ts = orig(ch, text, thread_ts); store[(ch, ts)] = text; return ts
    slack.post = post; br.post = post
    br.readback = lambda ch, ts, th=None: store.get((ch, ts))
    return br, hc, slack, flags, log
def item(topic, text): return {"op": "post", "topic": topic, "text": text, "by": "inspector"}

# ---- 1 the bridge takes the id from the private folder (Conf) ----
br, hc, slack, flags, log = wired()
assert br.owner_channel == OWN, "the owner channel id reaches the bridge"

# ---- 2 #3767 owner-ask goes the Dot route: top-level FACTORY INFO in the dot channel, no owner mention, read back FOUND; the owner channel gets nothing; news is refused (#5270) ----
assert br.outbox(item("owner-ask", "Is the test ok?")) == "posted"
assert br.outbox(item("news", "A merge landed")) == "refused"
assert slack.posts == [(DOTC, "FACTORY INFO QUESTION FOR OWNER: Is the test ok?", None)], f"top-level in the dot channel, no mention: {slack.posts}"
assert sum("FOUND 1 of 1" in l for l in log) == 1, f"every write is read back and says FOUND: {log}"
assert not [p for p in slack.posts if p[0] in (OWN, E.OWNER) or f"<@{E.OWNER}>" in p[1]], "no post to the owner channel, to the owner id or with an owner mention"

# ---- 3 nothing of it lands in a public channel; other topics unchanged ----
assert not [p for p in slack.posts if p[0] in PUBLIC | {FROM, OWN}], "nothing in a public, from-dot or owner channel"
assert br.outbox(item("alarms", "disk low")) == "posted" and slack.posts[-1] == ("Calarms", "disk low", None), "existing topics unchanged (plain, own channel)"

# ---- 4 the guards of every post still hold on the Dot route ----
n = len(slack.posts)
assert br.outbox(item("owner-ask", f"hi {E.NAMES[0]}")) == "dropped" and br.outbox(item("owner-ask", "token xoxb-1111111111-aaaaaaaaaa")) == "dropped" and len(slack.posts) == n, "kid name and secrets are dropped"
assert br.outbox(item("owner-ask", "hey <@U0BOT> @here")) == "posted" and slack.posts[-1][1] == "FACTORY INFO QUESTION FOR OWNER: hey", "every mention is removed, the owner's too"

# ---- 5 an owner channel in the private folder is NOT used; no dot channel: refused, flagged, the inspector told (not silent) ----
br, hc, slack, flags, log = wired(owner_channel="")
assert br.outbox(item("owner-ask", "q?")) == "posted" and slack.posts[-1][0] == DOTC, "no owner channel: the same Dot route"
br, hc, slack, flags, log = wired(owner_channel=OWN); br.dot_channel = ""
assert br.outbox(item("owner-ask", "q?")) == "refused" and not slack.posts and "out:owner-route-missing" in flags and any("OWNER ROUTE" in t for r, t in hc if r == "inspector"), "no dot channel: nothing posted anywhere else, flagged, the inspector is told"

# ---- 6 the owner script ----
S = HERE.parent / "owner_scripts" / "2084_slack_owner_channel.py"
spec = importlib.util.spec_from_file_location("s2084", S); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
home = Path(tempfile.mkdtemp(prefix="oh-")); sd = home / "slack"; sd.mkdir()
for k, v in (("bot_token", "xoxb-fake"), ("owner_id", "U0OWNER01"), ("bot_id", "U0BOT0001")): (sd / k).write_text(v + "\n")
class Api:
    def __init__(s, members=("U0BOT0001", "U0OWNER01"), listed=(), fail=None): s.calls, s.members, s.listed, s.fail = [], list(members), list(listed), fail
    def __call__(s, method, **kw):
        s.calls.append((method, kw))
        if s.fail and method == s.fail[0]: raise m.SlackError(f"{method}: {s.fail[1]}" + (" (needs groups:write)" if s.fail[1] == "missing_scope" else ""))
        if method == "conversations.list": return {"ok": True, "channels": s.listed}
        if method == "conversations.create": return {"ok": True, "channel": {"id": "CNEWOWN1"}}
        if method == "conversations.members": return {"ok": True, "members": s.members}
        return {"ok": True}
before = sorted(p.name for p in sd.iterdir())
api = Api(); assert m.main(check=True, d=sd, api=api) == 0 and sorted(p.name for p in sd.iterdir()) == before and not [c for c in api.calls if c[0] != "conversations.list"] and not list(home.glob("slack.bak-*")), "--check changes nothing"
api = Api(); assert m.main(d=sd, api=api) == 0
cr = [kw for meth, kw in api.calls if meth == "conversations.create"]; assert len(cr) == 1 and cr[0]["name"] == "factory-owner" and cr[0]["is_private"] == "true", "created PRIVATE, named by the prefix rule"
inv = [kw for meth, kw in api.calls if meth == "conversations.invite"]; assert len(inv) == 1 and inv[0]["users"] == "U0OWNER01", "only the owner is invited (the bot creates it)"
assert (sd / "owner_channel").read_text().strip() == "CNEWOWN1" and list(home.glob("slack.bak-*")), "id saved, backup first"
api = Api(listed=[{"name": "factory-owner", "id": "CNEWOWN1", "is_private": True}]); assert m.main(d=sd, api=api) == 0 and not [c for c in api.calls if c[0] in ("conversations.create", "conversations.invite")], "a second run changes nothing"
api = Api(members=("U0BOT0001", "U0OWNER01", "U0DOT0001"), listed=[{"name": "factory-owner", "id": "COTHER", "is_private": True}]); assert m.main(d=sd, api=api) == 1, "an existing channel with a third member is not used (owner only)"
api = Api(listed=[{"name": "factory-owner", "id": "CPUB", "is_private": False}]); assert m.main(d=sd, api=api) == 1 and not [c for c in api.calls if c[0] in ("conversations.create", "conversations.invite")], "#4263 an existing PUBLIC channel is not reused"
sd2 = home / "slack2"; sd2.mkdir()
for k, v in (("bot_token", "xoxb-fake"), ("owner_id", "U0OWNER01"), ("bot_id", "U0BOT0001")): (sd2 / k).write_text(v + "\n")
import io, contextlib
buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = m.main(d=sd2, api=Api(fail=("conversations.create", "missing_scope")))
out = buf.getvalue(); assert rc == 1 and "groups:write" in out and "2084_slack_owner_channel.py" in out and not (sd2 / "owner_channel").exists(), "a missing scope: nothing changed, the scope and the script path are named, no crash"
assert subprocess.run([sys.executable, str(S), "--nope"], capture_output=True).returncode == 2, "an unknown flag stops with exit 2"

# ---- 7 docs and the owner to-do item ----
doc = (HERE.parent.parent / "docs" / "agents" / "slack-bridge.md").read_text(encoding="utf-8")
assert "factory-owner" in doc, "docs/agents/slack-bridge.md names the channel"
assert "slack-owner-channel" in (HERE / "owner_todo_seed.json").read_text(encoding="utf-8"), "owner to-do item exists"
print("ok test_slack_owner_channel")
