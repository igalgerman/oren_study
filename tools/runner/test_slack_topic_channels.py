"""#2441 five more topic channels (3repos, slack-io, game, usage-governor, infra): each is on the allow-list, posted to and read, an unknown one is still refused,
nothing prints a channel id. Fakes only (synthetic channel ids). Run: python3 tools/runner/test_slack_topic_channels.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-topics-")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import slack_bridge as B, slack_threads as T

NEW = ("3repos", "slack-io", "game", "usage-governor", "infra")
OLD = ("inspector", "orchestrator", "merges", "alarms", "reports", "todo", "questions", "news")
assert B.ALLOWED_TOPICS == OLD + NEW, "the old eight stay, the five are added"

class API:
    def __init__(s): s.chans = {}
    def list(s): return [{"id": i, "name": n} for i, n in s.chans.items()]
    def create(s, name): cid = "CSYN" + str(len(s.chans)); s.chans[cid] = name; return cid
    def archive(s, cid): pass
api = API(); tp = B.Topics(api)
class Out:
    def __init__(s): s.posted, s.flags, s.sent = [], [], []
    def post(s, ch, text): s.posted.append((ch, text)); return f"{len(s.posted)}.1"
    def flag(s, r): s.flags.append(r)
    def send(s, role, text): s.sent.append((role, text)); return 0
out = Out(); br = B.Bridge("U1", send=out.send, flag=out.flag, names=("zz",), api_topics=tp, post=out.post, state={})
a = T.allow()
for t in NEW:
    ch = tp.ensure(t); assert api.chans[ch] == "factory-" + t, "the channel is factory-<topic>"
    assert br.outbox({"op": "post", "topic": t, "text": "line " + t, "by": "inspector"}) == "posted" and out.posted[-1] == (ch, "line " + t), f"{t}: posted"
    assert T.can_post("factory-" + t, a) and T.can_read("factory-" + t, a), f"{t}: on the post and the read list"
# read: an owner message from each new channel reaches the inspector through Bridge.handle (the real read path)
for i, t in enumerate(NEW):
    ch = tp.ensure(t); before = len(out.sent)
    br.handle({"envelope_id": f"E{i}", "type": "events_api", "payload": {"event": {"type": "message", "user": "U1", "text": "hello " + t, "ts": f"7.{i}", "channel": ch}}})
    assert len(out.sent) == before + 1 and out.sent[-1][0] == "inspector" and "hello " + t in out.sent[-1][1], f"{t}: an owner message is read and forwarded"
    assert f"channel {ch}," in out.sent[-1][1], f"{t}: the existing forward format names the channel id (hc message to the inspector, never GitHub)"
# the old rules are unchanged
assert T.can_read("factory-questions", a) and not T.can_read("factory-news", a) and T.can_post("factory-news", a)
# an unknown topic / channel is still refused
for bad in ("random", "general", "tasks", "dot", "3repos2"):
    try: tp.ensure(bad); raise SystemExit(f"topic {bad!r} must be refused")
    except ValueError: pass
    assert not T.can_post("factory-" + bad, a) and not T.can_read("factory-" + bad, a), bad
n = len(out.posted); assert br.outbox({"op": "post", "topic": "random", "text": "x", "by": "inspector"}) != "posted" and len(out.posted) == n, "an unknown topic posts nothing"
# no channel id in a flag or a message to the inspector
assert not any("CSYN" in x for x in out.flags) and not any("CSYN" in t for _, t in out.sent if not t.startswith(B.HEADER)), "no channel id in a log line or an alarm (the owner-text forward is the hc message to the inspector)"
print("ok")
