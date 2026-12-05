"""#2445 private topic channels: the topic list asks for private channels too, a failed topic post alarms, and the one-time 'make the channels private' message to the owner.
Fakes only. Run: python3 tools/runner/test_slack_private_topics.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-priv-")
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import slack_bridge as B, slack_io as IO, slack_private_notice as PN

# 1 the live call asks for both types
seen = {}
orig = IO.api; IO.api = lambda method, bot, **kw: (seen.update(kw), {"channels": []})[1]
try: IO.SlackTopicsApi("x").list()
finally: IO.api = orig
assert seen["types"] == "public_channel,private_channel", seen

# 2 a private channel in the fake list is found: no create (no name_taken)
class API:
    def __init__(s): s.calls = []; s.chans = [{"id": "CPRIV1", "name": B.channel_name("questions"), "is_private": True}]
    def list(s): return list(s.chans)
    def create(s, name): s.calls.append(name); raise RuntimeError("name_taken")
    def archive(s, cid): pass
api = API(); assert B.Topics(api, allowed=("questions",)).ensure("questions") == "CPRIV1" and not api.calls, "private channel found, nothing created"

# 3 alarm on name_taken / channel_not_found, once per hour
class Bad:
    allowed = ("news",); cache = {}
    def __init__(s, err): s.err = err
    def ensure(s, t): raise RuntimeError(s.err)
sent, now = [], [1000.0]
br = B.Bridge("U1", send=lambda r, t: sent.append((r, t)) or 0, flag=lambda r: None, names=("zz",), clock=lambda: now[0], api_topics=Bad("name_taken"), post=lambda c, t: "1")
br.digest.due = lambda: [("news", "hello")]
br.flush(); assert len(sent) == 1 and "name_taken" in sent[0][1] and sent[0][0] == "inspector", sent
br.flush(); assert len(sent) == 1, "one alarm per hour"
now[0] += 4000; br.api_topics = Bad("channel_not_found"); br.flush(); assert len(sent) == 2 and "channel_not_found" in sent[1][1]
br.api_topics = Bad("ratelimited"); now[0] += 4000; br.flush(); assert len(sent) == 2, "other errors: no topic alarm"

# 4 the one-time follow-up
class L:
    def __init__(s, ids): s.ids = ids
    def list(s): return [{"id": i, "name": n} for i, n in s.ids]
posts, alarms, marker = [], [], Path(tempfile.mkdtemp(prefix="pn-")) / "m.done"
chs = [("COWN", "factory-owner")] + [(f"C{i}", "factory-" + n) for i, n in enumerate(PN.CHANNELS)]
t = [10000.0]; clock = lambda: t[0]; PN._last[0] = 0.0
run = lambda api, ch="COWN", post=None: PN.run(api, post or (lambda c, x: posts.append((c, x))), ch, alarms.append, clock=clock, marker=marker)
assert run(L([("CX", "other")])) == "wait" and not posts, "private owner channel not listed yet: not live, no post"
t[0] += 700; assert run(L(chs), ch="") == "no-channel"
t[0] += 700; assert run(L(chs)) == "posted" and len(posts) == 1 and posts[0][0] == "COWN" and all(f"<#C{i}>" in posts[0][1] for i in range(5)), posts
t[0] += 700; assert run(L(chs)) == "done" and len(posts) == 1, "second pass does not post"
marker.unlink(); t[0] += 700
def boom(c, x): raise RuntimeError("nope")
assert run(L(chs), post=boom) == "failed" and alarms and not marker.exists(), "failed post alarms, retries later"
print("ok slack private")
