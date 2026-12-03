"""#1857 Slack organization: question threads, reaction = answer (T2), news digest cap, oren-dot wake/round trip/rate limit/alarm. Fakes only.
Run: python3 tools/runner/test_slack_threads.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import slack_bridge as B, slack_threads as T

OWNER, DOT, BOT = "U0OWNER01", "U0DOT0001", "U0BOT0001"
class P:
    def __init__(s): s.posts = []
    def __call__(s, ch, text): s.posts.append((ch, text)); return f"{len(s.posts)}.5"

# one question = one thread; the same question is never posted twice; a closed one is closed
p = P(); qt = T.QuestionThreads(p, OWNER, {})
new = qt.sync("CQ", ["pick A or B?", "ship it?"]); assert len(new) == 2 and len(p.posts) == 2, "two questions = two threads"
assert qt.sync("CQ", ["pick A or B?", "ship it?"]) == [] and len(p.posts) == 2, "no repeat posts"
assert qt.sync("CQ", ["token xoxb-1234567890-aaaaaaaaaa"]) == [], "a secret line is never posted"
# reaction: owner id only, on the question's own message
q1 = new[0]; ts1 = qt.q[q1]["ts"]
qt.sync("CQ", ["pick A or B?", "ship it?"])
bad = {"type": "reaction_added", "user": "U0OTHER", "reaction": "+1", "item": {"ts": ts1, "channel": "CQ"}}
assert qt.reaction(bad) is None and qt.q[q1]["open"], "a reaction from a wrong user id is ignored"
assert qt.reaction({**bad, "user": OWNER, "item": {"ts": "99.9", "channel": "CQ"}}) is None, "a reaction on another message is ignored"
assert qt.reaction({**bad, "user": OWNER, "reaction": "tada"}) is None, "an unknown emoji is no answer"
assert qt.reaction({**bad, "user": OWNER}) == (q1, "yes"), "the owner's thumbs-up answers that question"
assert qt.reaction({**bad, "user": OWNER}) is None, "an answer counts once"
assert T.QuestionThreads(P(), "", {}).reaction({**bad, "user": ""}) is None, "no owner id configured: nobody counts"

# news digest is capped (one per hour, DAILY_CAP a day)
now = [10 * 86400.0]; d = B.Digest(lambda: now[0], {}); posted = 0
for i in range(100):
    d.add("news", f"update {i}"); posted += len(d.due()); now[0] += 3600
assert 0 < posted <= B.DAILY_CAP * 5 and posted < 100, "the digest is capped, no mass posts"
assert "news" in B.ALLOWED_TOPICS and T.can_post("oren-news") and not T.can_read("oren-news"), "read and post are separate lists"

# oren-dot: wake = top-level post, round trip in the same thread, rate limit with a queue, alarm
clk, alarms, dp = [1000.0], [], P(); st = {}
dl = T.DotLink(dp, DOT, BOT, st, clock=lambda: clk[0], alarm=alarms.append, channel="CD")
assert not T.DotLink(dp, DOT, DOT, {}, channel="CD").ids_ok() and T.DotLink(dp, DOT, DOT, {}, channel="CD").request("x") is None, "both bot ids verified (and different)"
rid = dl.request("how is the build?"); assert dl.flush() == [rid] and dp.posts[0][0] == "CD", "posted top-level in the dot channel"
ts = dl.pending[rid]["ts"]
reply = lambda text, **kw: {"type": "message", "user": DOT, "text": text, "thread_ts": ts, **kw}
assert dl.feed(reply(f"FACTORY OK {rid}", user="U0OTHER")) is None, "a stranger does not answer"
assert dl.feed(reply(f"FACTORY OK {rid}", thread_ts="1.1")) is None, "another thread does not answer"
assert dl.feed(reply("FACTORY OK dq-000000")) is None, "another id does not answer"
assert dl.feed(reply(f"FACTORY NO {rid}")) == ("NO", rid), "same thread, same id, from the dot: answered"
assert dl.feed(reply(f"FACTORY NO {rid}")) is None, "once"
r2 = dl.request("slow one"); dl.flush(); clk[0] += 9 * 60; assert dl.check() == [] and not alarms
clk[0] += 2 * 60; assert dl.check() == [r2] and len(alarms) == 1 and dl.check() == [], "one alarm after N minutes, once"
# burst: 40 requests at once; the limit holds, none lost
bp, bst, bc = P(), {}, [5000.0]; bl = T.DotLink(bp, DOT, BOT, bst, clock=lambda: bc[0], channel="CD"); ids = [bl.request(f"r{i}") for i in range(40)]
per, tot = [], 0
while bl.queue:
    per.append(len(bl.flush())); bc[0] += 61
assert max(per) <= T.allow()["dot"]["rate_max"] and sum(per) == 40 and len(set(ids)) == 40 and len(bp.posts) == 40, "burst: limit holds, none lost"
bl2 = T.DotLink(bp, DOT, BOT, {}, clock=lambda: 1.0, channel="CD"); a = [bl2.request("z") for _ in range(2)]; bl2.flush(); assert len(bl2.sent) == 2
assert bl2.request("pass" "word: hunter2hunter2") is None, "a secret never goes to the dot"
# through the bridge: a reaction reaches the inspector only from the owner id
out = []; br = B.Bridge(OWNER, send=lambda r, t: out.append((r, t)) or 0, flag=lambda w: None, names=["דמיון"]); bp2 = P(); br.threads = T.QuestionThreads(bp2, OWNER, {})
k = br.threads.sync("CQ", ["one decision?"])[0]; rx = lambda u: {"type": "events_api", "envelope_id": "E", "payload": {"event": {"type": "reaction_added", "user": u, "reaction": "+1", "item": {"ts": br.threads.q[k]["ts"], "channel": "CQ"}}}}
br.handle(rx("U0OTHER")); assert out == [], "wrong user id: nothing reaches the inspector"
br.handle(rx(OWNER)); assert len(out) == 1 and out[0][0] == "inspector" and k in out[0][1] and "yes" in out[0][1], "owner id: one line to the inspector"
print("OK slack_threads")
