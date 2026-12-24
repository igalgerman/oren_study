"""#2445 private topic channels: the topic list asks for private channels too, a failed topic post alarms. (#3370: the one-time 'make the channels private' message was removed with the topic channels.)
Fakes only. Run: python3 tools/runner/test_slack_private_topics.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-priv-")
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import slack_bridge as B, slack_io as IO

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
    allowed = ("inspector",); cache = {}
    def _check(s, t): pass
    def __init__(s, err): s.err = err
    def ensure(s, t): raise RuntimeError(s.err)
sent, now = [], [1000.0]
br = B.Bridge("U1", send=lambda r, t: sent.append((r, t)) or 0, flag=lambda r: None, names=("zz",), clock=lambda: now[0], api_topics=Bad("name_taken"), post=lambda c, t: "1")
def say(n): br.outbox({"by": "inspector", "op": "post", "topic": "inspector", "text": f"hello {n}"})      # #3370 a topic post whose channel cannot be made
def held(): return (br.noise.st.get("alarm_hold") or {}).get("items", [])      # #5038 SLACK TOPIC POST FAILED waits for the inspector's 3 h dot digest
say(1); br.flush(); assert sent == [] and len(held()) == 1 and "name_taken" in held()[0], (sent, held())
say(2); br.flush(); assert len(held()) == 1, "one alarm per hour"
now[0] += 4000; br.api_topics = Bad("channel_not_found"); say(3); br.flush(); assert len(held()) == 2 and "channel_not_found" in held()[1]
br.api_topics = Bad("ratelimited"); now[0] += 4000; say(4); br.flush(); assert len(held()) == 2 and sent == [], "other errors: no topic alarm"

print("ok slack private")
