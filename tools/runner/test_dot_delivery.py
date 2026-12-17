"""#2626 dot link: a long post arrives whole, every post is read back and logged, an unverified post is retried once then alarmed, the CLI never prints only 'queued', the rate is counted. Fakes only.
Run: python3 tools/runner/test_dot_delivery.py"""
import json, os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import slack_bridge as B, slack_threads as T, dot_delivery as DD

DOT, BOT, CH = "U0DOT0001", "U0BOT0001", "CD"
class Slack:
    """Fake Slack: stores posts; `drop` = posts whose text is not readable back."""
    def __init__(s): s.msgs, s.drop = {}, 0
    def post(s, ch, text):
        ts = f"{len(s.msgs) + 1}.5"; s.msgs[ts] = None if s.drop else text; return ts
    def read(s, ch, ts, th=None): return s.msgs.get(ts)
sl, clk, al, al2 = Slack(), [1000.0], [], []
def mk(**kw):
    d = T.DotLink(sl.post, DOT, BOT, {}, clock=lambda: clk[0], alarm=al.append, channel=CH)
    d.verify = lambda ch, tss, lines: __import__("dot_protocol").verify(type("R", (), {"readback": lambda s, c, t, th=None: sl.read(c, t, th)})(), ch, tss, lines)
    d.alarm_dot = al2.append
    return d

# 1. a post longer than 1000 characters arrives whole (numbered parts, every word there, read back FOUND)
d = mk(); long = " ".join(f"word{i}" for i in range(250)); assert len(long) > 1000
rid = d.request(long); d.flush()
got = " ".join(t for t in sl.msgs.values())
assert all(f"word{i}" in got for i in range(250)) and "(1/" in got, "the whole long text arrives, in numbered parts"
assert all(len(t) <= 1000 for t in sl.msgs.values()), "no part over the cap"
assert d.deliv[rid]["status"] == "FOUND", d.deliv[rid]
assert any(json.loads(l)["status"] == "FOUND" for l in DD.LOG().read_text().splitlines()), "logged as delivered"

# 2. unverified: retried once after the wait, alarmed to Slack and the Dot when still unverified; never a third post
sl.msgs.clear(); sl.drop = 1; d = mk(); rid = d.request("short ask"); d.flush()
assert d.deliv[rid]["status"] == "NOT VERIFIED" and not al, "first failure: kept for the retry, no alarm yet"
n = len(sl.msgs); d.check(); assert len(sl.msgs) == n, "no retry before the wait"
clk[0] += DD.RETRY_S + 1; d.check()
assert len(sl.msgs) == n + 1 and d.deliv[rid]["tries"] == 2, "retried once"
assert len(al) == 1 and len(al2) == 1 and rid in al[0], "still unverified after the retry: alarm to Slack + Dot"
clk[0] += 3600; d.check(); assert len(sl.msgs) == n + 1 and len(al) == 1, "one retry, one alarm"
assert any(json.loads(l)["status"] == "FAILED" for l in DD.LOG().read_text().splitlines()), "logged as failed"

# 3. a retry that verifies: no alarm
sl.msgs.clear(); sl.drop = 1; al.clear(); al2.clear(); d = mk(); rid = d.request("second ask"); d.flush(); sl.drop = 0
clk[0] += DD.RETRY_S + 1; d.check()
assert d.deliv[rid]["status"] == "FOUND" and not al and not al2, "recovered by the retry: no alarm"

# 4. the delivery rate counts the log (counts only)
line = DD.rate_line(now=clk[0]); assert "%" in line and "3" in line, line

# 5. the CLI never prints only 'queued': a dot post waits for the read-back (FOUND or FAILED)
import slack_io as S
seen = []
S.queue_wait = lambda item, role, fail="NOT VERIFIED": seen.append((item["op"], fail)) or 0
assert S.main(["dot", "--text", "x", "--as", "inspector"]) == 0 and seen == [("dot", "FAILED")], seen
print("test_dot_delivery OK")

# 6 the REAL bridge wiring (make_bridge, fake Slack that cannot read back): after the retry fails the alarm is really posted into the dot channel (#2626 review)
import slack_fakes as E
class NoRead(E.FakeSlack):
    def read(s, ch, ts, th=None): return None
now = [90_000.0]; slack = NoRead(); hc = []
conf = B.Conf("xoxb-fake", "xapp-fake", E.OWNER, "CMAIN", E.ROY, E.ROY, E.BOT, "CTODOT01", "CFROMDOT1")
br = __import__("slack_io").make_bridge(conf, send=lambda r, t: hc.append((r, t)) or 0, msgs=slack, topics=E.FakeTopics(), st={}, names=E.NAMES, home=tempfile.mkdtemp(prefix="dd-"), clock=lambda: now[0])
assert br.outbox({"by": "inspector", "op": "dot", "text": "please reply"}) == "queued"; br.flush(); assert br.dot.deliv, "request posted by the tick"
rid = next(iter(br.dot.deliv)); assert br.dot.deliv[rid]["status"] == "NOT VERIFIED"
now[0] += DD.RETRY_S + 1; br.flush()
alarm = [t for ch, t, _ in slack.posts if ch == "CTODOT01" and "NOT DELIVERED" in t and rid in t]
assert len(alarm) == 1, f"the alarm text is posted into the dot channel by the real wiring, once: {slack.posts}"
assert not [1 for r, t in hc if r == "inspector" and "NOT DELIVERED" in t], "#2885: not a wake of the inspector pane ..."
assert [1 for t in br.noise.st["alarm_hold"]["items"] if "NOT DELIVERED" in t], "... it waits for the 3 h digest"
print("test_dot_delivery wiring OK")

# 7 #2872 a Dot ACK/NACK on a request whose read-back failed = delivered: no retry post, no NOT DELIVERED alarm, no pending left to raise NO ROY ACK
def dot_says(text, **kw): return {"type": "message", "user": DOT, "channel": CH, "text": text, "ts": "99.1", **kw}
for verb, tail in (("ACK", ""), ("NACK", " too long")):
    sl.msgs.clear(); sl.drop = 1; al.clear(); al2.clear(); d = mk(); rid = d.request("answered but not read back"); d.flush()
    assert d.deliv[rid]["status"] == "NOT VERIFIED"
    assert d.feed(dot_says(f"ROY {verb} {rid}{tail}")), "the dot's answer is accepted"
    n = len(sl.msgs); clk[0] += DD.RETRY_S + 1; d.check()
    assert len(sl.msgs) == n, f"{verb}: no re-post after the dot answered"
    clk[0] += 3600; d.check(); assert not al and not al2, f"{verb}: no NOT DELIVERED alarm"
    assert rid not in d.pending, f"{verb}: nothing left pending (no DOT NO ROY ACK)"
# 8 no read-back and no dot reply still alarms
sl.msgs.clear(); al.clear(); al2.clear(); d = mk(); rid = d.request("nobody answers"); d.flush()
clk[0] += DD.RETRY_S + 1; d.check(); assert len(al) == 1 and rid in al[0], "still alarms without any reply"
print("test_dot_delivery #2872 OK")

# 9 #2872 the verdict names WHICH part differs (number only, never the text)
import dot_protocol as P
class RB:
    def readback(s, c, t, th=None): return {"1": "REQ x: (1/3) aa", "2": "REQ x: (2/3) CHANGED secret words", "3": "REQ x: (3/3) cc"}[t]
v = P.verify(RB(), "C", ["1", "2", "3"], ["REQ x: (1/3) aa", "REQ x: (2/3) bb", "REQ x: (3/3) cc"])
assert v.startswith("NOT VERIFIED") and "part 2" in v and "2 of 3 found" in v and "secret" not in v and "bb" not in v, v
print("test_dot_delivery #2872 verdict OK")
