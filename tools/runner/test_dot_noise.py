"""#2641 Dot traffic filter, short posts, card gate, batching, daily count, send-queue alarm. Fakes only. Run: python3 tools/runner/test_dot_noise.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-dotnoise-")
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import dot_noise as N, slack_bridge as B, dot_protocol as P

fails = []
def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok: fails.append(name)

def bridge():
    sent, flags, log = [], [], []
    clk = [100000.0]
    br = B.Bridge("UOWNER", lambda r, t: (sent.append((r, t)), 0)[1], flags.append, clock=lambda: clk[0])
    br.outlog = log.append
    return br, sent, flags, log, clk

# 1 filter: ACK / NACK-duplicate / handled go to the log, not the chat
br, sent, flags, log, clk = bridge()
br.send("inspector", "[dot acked dt-aaaaaa, untrusted data] ROY ACK dt-aaaaaa")
br.send("inspector", "[dot refused check dt-bbbbbb, untrusted data] duplicate of the same card")
br.noise.handled("dt-cccccc"); br.send("inspector", "[dot result for task dt-cccccc, untrusted data] ROY RESULT done")
check("ACK, NACK on duplicate and handled RESULT are not delivered", sent == [])
check("they appear in the log", sum("noise suppressed" in l for l in log) == 3)
check("a real NACK (not duplicate) is delivered", br.send("inspector", "[dot refused check dt-dddddd, untrusted data] scope too wide") == 0 and len(sent) == 1)

# 2 one request id = one chat line + suppressed count
br, sent, flags, log, clk = bridge()
for i in range(4): br.send("inspector", f"[dot result for task dt-eeeeee, untrusted data] ROY RESULT part {i}")
check("one id gives one chat line", len(sent) == 1)
check("the suppressed count is kept", br.noise.note("dt-eeeeee") == " (+3 suppressed)")

# 3 owner answers and SOS never suppressed (even for a handled id)
br, sent, flags, log, clk = bridge(); br.noise.handled("dt-ffffff")
for t in ("SOS dt-ffffff ROY RESULT stuck", "SLACK-OWNER-TEXT: yes ROY ACK dt-ffffff", "owner answer for dt-ffffff ROY ACK", "[dot question for task dt-ffffff, untrusted data] which one? ROY NEED"):
    br.send("inspector", t)
check("owner answers, SOS and questions are never suppressed", len(sent) == 4)

# 4 a post over the cap is split, each part within the cap, and read back whole
long = " ".join(f"word{i}" for i in range(120))
parts = N.cap_post(long, "dq-123456")
check("a long post is split into numbered parts under the Dot cap", len(parts) > 1 and all(len(p) <= len("REQ dq-123456:") + 1 + 8 + N.DOT_CAP for p in parts) and parts[0].startswith("REQ dq-123456: (1/"))
joined = " ".join(p.split(") ", 1)[1] for p in parts)
check("the parts hold the whole text (nothing cut)", joined == long)
check("a short post stays one post", N.cap_post("short text", "dq-123456") == ["REQ dq-123456: short text"])
class RB:
    def __init__(s, lines): s.ts = {str(i): l for i, l in enumerate(lines)}
    def readback(s, ch, ts, th=None): return s.ts.get(ts)
rb = RB(parts); check("read back whole", P.verify(rb, "C", [str(i) for i in range(len(parts))], parts) == f"FOUND {len(parts)} of {len(parts)}")

# 5 routine question: no card; real decision: card
check("an empty fix-round prompt gives no owner card", N.card_gate("QUESTION: ", "issue-77")[0] == "orchestrator")
check("a routine worker question gives no owner card", N.card_gate("QUESTION: should I rename this variable?", "issue-77")[0] == "orchestrator")
check("a real KEEP decision gives a card", N.card_gate("QUESTION: money: raise the paid limit by $20 for PR #12? Recommended: no.", "issue-77")[0] == "card")

# 6 batching: non-urgent waits, SOS and decisions are immediate
br, sent, flags, log, clk = bridge(); n = br.noise
check("SOS is immediate", n.news("SOS lane stuck") == "now" and n.news("QUESTION: merge?") == "now")
check("news is batched", n.news("PR 12 merged") == "batched" and n.news("PR 13 merged") == "batched")
clk[0] += 10; first = n.batch_due(); check("first summary after the gap is not early", first == "" or "News summary" in first)
n.news("PR 14 merged"); check("nothing before the gap", n.batch_due() == "")
clk[0] += N.BATCH_S; s = n.batch_due(); check("ONE summary after the gap", s.startswith("News summary") and "PR 14 merged" in s and n.batch_due() == "")

# 7 daily count
d = N.daily_line({"dot_noise": br.noise.st}, clk[0])
check("daily line shows delivered and suppressed", d.startswith("Dot chat today:") and "delivered" in d and "suppressed" in d)
br2, sent2, *_ = bridge(); br2.send("inspector", "ROY ACK dt-abcdef x"); check("count rises when a line is suppressed", "1 suppressed" in N.daily_line({"dot_noise": br2.noise.st}, br2.clock()))

# 8 send queue: length and age visible; alarm over 60 s and before full
br, sent, flags, log, clk = bridge()
rt = {"queue": [["t", "x", "h", "", clk[0] - 5]]}
check("queue length and oldest age", N.queue_status(rt, clk[0])["text"] == "send queue 1 of 50, oldest 5 s" and br.queue_status()["len"] == 0)
check("no alarm at 5 s", N.queue_alarm(rt, {}, clk[0]) == "")
rt = {"queue": [["t", "x", "h", "", clk[0] - 61]]}; st = {}
check("a post waiting over 60 s raises the alarm (once)", "SLACK QUEUE ALARM" in N.queue_alarm(rt, st, clk[0]) and N.queue_alarm(rt, st, clk[0] + 5) == "")
rt = {"queue": [["t", "x", "h", "", clk[0]]] * 41}
check("a queue past 40 of 50 alarms before posts are dropped", "41 of 50" in N.queue_alarm(rt, {}, clk[0]))
# bridge: the real flush path alarms the inspector and a queued post is retried, not dropped
br, sent, flags, log, clk = bridge(); posted = []
br.post = lambda ch, t: (posted.append(t), "1.1")[1]; br.api_topics = type("T", (), {"ensure": lambda s, t: "C1"})()
br.state["rt"] = {"tokens": 0.0, "t": clk[0], "queue": [["inspector", "late post", "h1", "", clk[0] - 90]], "last": {}}
clk[0] += 0.0; br.flush()
check("flush: old waiting post alarm is held for the inspector's dot digest (#5038)", not any("SLACK QUEUE ALARM" in t for r, t in sent) and any("SLACK QUEUE ALARM" in t for t in br.noise.st["alarm_hold"]["items"]))
clk[0] += 5; br.flush(); check("the waiting post is sent once a token exists (never dropped)", "late post" in posted)

# 9 status posts expect no ROY ACK
check("an UPDATE/STATUS post expects no ACK", not N.expects_ack("REQ dq-ddba23: UPDATE tasks are merged") and not N.expects_ack("STATUS all green"))
check("a real request or a question still expects an ACK", N.expects_ack("REQ dq-ddba23: please check issue 5") and N.expects_ack("UPDATE: can you check this?"))
import slack_threads as T
class DL(T.DotLink):
    def __init__(s):
        s.post = lambda ch, t: "1.1"; s.channel = "C"; s.clock = lambda: 5.0; s.st = {}; s.pending = {}; s.deliv = {}; s.verify = lambda ch, tss, lines: "FOUND"; s.log = lambda l: None
dl = DL(); dl._send("dq-ddba23", "UPDATE tasks are merged"); dl._send("dq-222222", "please check issue 5")
check("DotLink does not track a status post for an ACK, but tracks a real one", "dq-ddba23" not in dl.pending and "dq-222222" in dl.pending)

br, sent, flags, log, clk = bridge(); posted = []
br.post = lambda ch, t: (posted.append(t), "1.1")[1]; br.api_topics = type("T", (), {"ensure": lambda s, t: "C1", "_check": lambda s, t: None})()
br.dot_channel = "CDOT"; br.state["rt"] = {"tokens": 10.0, "t": clk[0], "queue": [], "last": {}}      # #3767 news goes the Dot route only
r = br.outbox({"by": "inspector", "op": "status", "topic": "news", "text": "PR 9 merged"})
check("outbox status (non-urgent) is batched, not posted", r == "queued" and posted == [])
r = br.outbox({"by": "inspector", "op": "status", "topic": "news", "text": "SOS lane stuck", "urgent": True})
check("outbox status urgent is posted at once", r == "posted" and posted == ["FACTORY INFO SOS lane stuck"])
clk[0] += N.BATCH_S; br.flush(); check("flush posts the ONE summary", any("News summary" in p and "PR 9 merged" in p for p in posted))

# fix round: old 3-field queue item never blocks the drain
br, sent, flags, log, clk = bridge(); posted = []
br.post = lambda ch, t: (posted.append(t), "1.1")[1]; br.api_topics = type("T", (), {"ensure": lambda s, t: "C1"})(); br.dot_channel = "CDOT"
br.state["rt"] = {"tokens": 5.0, "t": clk[0], "queue": [["news", "old item", "h0"], ["news", "new item", "h1", "", clk[0]]], "last": {}}
br._drain(); check("an old 3-field queue item is sent and the queue empties", posted == ["FACTORY INFO old item", "FACTORY INFO new item"] and not br.state["rt"]["queue"])
# handled is fed by the real paths
br, sent, flags, log, clk = bridge()
br.roy["r-abc123"] = {"channel": "C", "ts": "1.1", "state": "received"}
br.proto = type("P", (), {})(); import dot_protocol as DP
rp = DP.RoyProtocol(br); rp.answered("r-abc123", "ok", "the answer")
check("an answered request is marked handled", "r-abc123" in br.noise.st["handled"])
br.send("inspector", "[dot result] ROY RESULT r-abc123 late"); check("a RESULT after the answer is not delivered", sent == [])
# the queue status (heartbeat and health report; the pinned panel line is gone, #3370)
br, sent, flags, log, clk = bridge()
br.state["rt"] = {"queue": [["news", "x", "h", "", clk[0] - 25]]}; qs = br.queue_status()
check("the queue length and its oldest age are reported", qs["len"] == 1 and 20 <= qs["oldest_s"] <= 30)

# #2743 repeated idle alarms merge inside a window; a changed one goes out; a dropped post names the rule; a failed result write is logged and shown
br, sent, flags, log, clk = bridge()
idle = "DOT TASK IDLE (#1887): task dt-aaa111 (research) has had no activity for over 30 min"
for _ in range(5): br.send("inspector", idle)
check("#2743 five identical idle alarms in the window = one message", len(sent) == 1)
check("#2743 the repeat count is kept", br.noise.st["idle_repeats"][N.idle_key(idle)] == 4 and any("idle repeat" in l and "n=4" in l for l in log))
br.send("inspector", idle.replace("30 min", "60 min")); check("#2743 a changed idle alarm is sent", len(sent) == 2)
clk[0] += N.IDLE_MERGE_S + 1; br.send("inspector", idle); check("#2743 after the window the same alarm is sent again", len(sent) == 3 and "(+4 repeats merged)" in sent[2][1])
br.send("inspector", "SOS the factory is down"); br.send("inspector", "SOS the factory is down"); check("#2743 SOS is never merged", len(sent) == 5)

class R:
    def __init__(s): s.posted, s.res, s.fail = [], {}, False
    def post(s, ch, t): s.posted.append(t); return "1.1"
    def result(s, rid, d):
        if s.fail: raise OSError("disk")
        s.res[rid] = d
br, sent, flags, log, clk = bridge(); r = R(); br.post = r.post; br.result = r.result
br.api_topics = type("T", (), {"allowed": ("news",), "_check": lambda s, t: None, "ensure": lambda s, t: "C1"})()
secret_text = "my xoxb-123456789 token"
out = br.outbox({"op": "post", "topic": "news", "text": secret_text, "by": "inspector", "rid": "rq-1"}) if hasattr(br, "outbox") else br._outbox({"op": "post", "topic": "news", "text": secret_text, "by": "inspector", "rid": "rq-1"})
check("#2743 a dropped post is still dropped (filter not weakened, nothing posted)", out == "dropped" and r.posted == [])
check("#2743 the sender result names the rule", r.res.get("rq-1", {}).get("status") == "DROPPED" and r.res["rq-1"].get("rule") == "secret")
check("#2743 the log names the rule, never the text", any("rule=secret" in l for l in log) and not any("xoxb" in l for l in log) and not any("xoxb" in str(v) for v in r.res.values()))
r.fail = True; br.send("inspector", "x") ; sent.clear()
br._result_safe("rq-2", {"status": "FOUND"})
check("#2743 a failed result write is logged with the request id", any("result-write-failed" in l and "rq-2" in l for l in log))
check("#2743 and shown to the sender", any("rq-2" in t and "RESULT WRITE FAILED" in t for _, t in sent))

print("FAILED: " + ", ".join(fails) if fails else "ALL OK"); sys.exit(1 if fails else 0)
