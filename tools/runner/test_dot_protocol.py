"""#2076 Dot protocol, Factory side: receipt, ETA, nudge, substantive answer, read-back, long messages in numbered parts. Fakes only (fake ids, no token, dummy kid name).
Seam: the wired bridge (slack_io.make_bridge) fed fake Slack events + its outbox; the pure helpers of dot_protocol.py.
Run: python3 tools/runner/test_dot_protocol.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-dotproto-")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import slack_bridge as B, slack_io as IO, slack_fakes as E, dot_protocol as P
import dot_approve as DA; DA.CARDS_TO_DOT = True      # #5270 only a mirrored card (CONFIRM) still waits for an ack; TASK / ACTION records are closed

TO, FROM = "CTODOT01", "CFROMDOT1"
STATE = """freeze: off
governor: lanes=3 stop=False pct=41
open PRs: 2
  #2077 Slack: owner mention kept
  #2016 draft Owner script: freeze the old repo
open issues: 40 (pack 10, core 7, blocked 2, in-progress 3)
three repos: T1 done"""

class Slack(E.FakeSlack):
    """Fake Slack that remembers what was posted so a read-back can find it (or not)."""
    def __init__(s): super().__init__(); s.lost = set(); s.read_fails = False
    def read(s, ch, ts, thread_ts=None):
        if s.read_fails: raise RuntimeError("missing_scope")
        for i, (c, t, th) in enumerate(s.posts):
            if c == ch and f"{i + 1}.77" == ts and i not in s.lost: return t
        return None

def wired(clk):
    hc, flags, slack = [], [], Slack()
    def send(role, text): hc.append((role, text)); return 0
    conf = B.Conf("xoxb-fake", "xapp-fake", E.OWNER, "CMAIN", E.ROY, E.ROY, E.BOT, TO, FROM)
    br = IO.make_bridge(conf, send=send, msgs=slack, topics=E.FakeTopics(), st={}, names=E.NAMES, home=tempfile.mkdtemp(prefix="dotproto-"), clock=lambda: clk[0])
    br.noise.hold_alarm = lambda t: False   # #2885: this test covers the alarm logic; the 3 h digest hold is tested in test_wake_rule_2885.py
    br.flag = flags.append; flags.clear(); br.proto.status_fn = lambda: STATE; br.dot_run = None
    return br, hc, slack, flags
def req(rid, text, ts): return E.EV(E.ROY, f"ROY REQUEST {rid} {text}", channel=FROM, ts=ts)
def thread(text, th, ts): return E.EV(E.ROY, text, channel=FROM, ts=ts, thread_ts=th)
def lines(slack, th=None): return [t for c, t, x in slack.posts if th is None or x == th]
def alarms(hc): return [t for r, t in hc if r == "inspector" and t.startswith("ROY REQUEST UNANSWERED (#2076)")]
def answer(br, rid, verdict="ok", **kw): return br.outbox({"op": "answer", "id": rid, "verdict": verdict, "by": "inspector", **kw})

# ---- 1 receipt first; a receipt alone never closes a request: after 10 min the bridge posts FACTORY ETA and raises ONE alarm ----
clk = [10_000.0]; br, hc, slack, flags = wired(clk)
br.handle(req("rq-1", "please look at the lane plan", "1.1"))
assert lines(slack, "1.1")[:1] == ["FACTORY ACK rq-1"], f"a quick receipt comes first, in the request's thread ({slack.posts})"
assert br.roy["rq-1"]["state"] == "received"
assert answer(br, "rq-1") == "answered" and br.roy["rq-1"]["state"] == "received", "FACTORY OK with no answer text is a receipt: the request stays open"
clk[0] += 9 * 60; br.flush(); assert not any(t.startswith("FACTORY ETA") for t in lines(slack)), "no ETA before 10 min"
clk[0] += 2 * 60; br.flush()
eta = [t for t in lines(slack, "1.1") if t.startswith("FACTORY ETA rq-1 ")]
assert len(eta) == 1 and len(eta[0]) > len("FACTORY ETA rq-1 ") + 10, f"after 10 min the bridge posts FACTORY ETA <id> <reason, time> itself ({lines(slack)})"
assert br.roy["rq-1"]["state"] == "eta-given"
assert alarms(hc) == [] and br.proto.st["open_n"] == 1, f"#4788 no inspector wake: only a count ({hc})"
clk[0] += 30 * 60; br.flush(); br.flush()
assert len([t for t in lines(slack) if t.startswith("FACTORY ETA")]) == 1 and alarms(hc) == [], "no second ETA, no wake"
br.handle(req("rq-2", "second thing", "2.1")); clk[0] += 11 * 60; br.flush()
assert alarms(hc) == [] and br.proto.st["open_n"] == 1, "a second silent request inside the same hour: its ETA goes out, the count waits (once per hour)"
fed = []; br.proto.board_fn = lambda n, ids: fed.append(n); clk[0] += 3600; br.flush()
assert alarms(hc) == [] and br.proto.st["open_n"] == 2, "next hour: the count of requests still open, still no wake"
assert fed == [2], f"the board feed gets the count ({fed})"
assert answer(br, "rq-1", detail="the lane plan is in docs, lane 3 is free") == "answered" and br.roy["rq-1"]["state"] == "answered", "a substantive answer closes it"
assert "FACTORY OK rq-1 the lane plan is in docs, lane 3 is free" in lines(slack, "1.1")

# ---- 2 a nudge reopens an answered request; the next tick posts a substantive answer ----
clk = [20_000.0]; br, hc, slack, flags = wired(clk)
br.handle(req("rq-3", "please look at the lane plan", "3.1")); answer(br, "rq-3", detail="lane plan: all clear"); assert br.roy["rq-3"]["state"] == "answered"
n = len(slack.posts); fwd = len(hc)
br.handle(thread("nudge, I cannot find it", "3.1", "3.2"))
assert br.roy["rq-3"]["state"] == "received" and br.roy["rq-3"].get("nudged"), "the nudge reopens the request"
br.flush()
posted = [t for c, t, th in slack.posts[n:] if th == "3.1"]
assert any("FACTORY OK rq-3 lane plan: all clear" in t for t in posted), f"the next tick posts the answer again, text visible ({posted})"
assert br.roy["rq-3"]["state"] == "answered", "and the request is closed again"
br.handle(thread("just a thanks", "3.1", "3.3")); assert br.roy["rq-3"]["state"] == "answered", "other thread text is not a nudge"
# a nudge for a request nobody answered gets an ETA at once (no 10 min wait) and the inspector is told
clk[0] += 1; br.handle(req("rq-4", "unrelated question", "4.1")); br.handle(thread("follow-up please", "4.1", "4.2")); br.flush()
assert any(t.startswith("FACTORY ETA rq-4") for t in lines(slack, "4.1")), "a nudge on an unanswered request is answered with an ETA at once"
assert any(r == "inspector" and "nudge" in t.lower() and "rq-4" in t for r, t in hc), "the inspector is told about the nudge"
# #5244: a thread ROY NACK/ACK for ANOTHER id is that request's ack, not a nudge of the thread's request, whatever its reason says
br.handle(req("rq-5", "please check the plan", "4.5")); answer(br, "rq-5", detail="plan checked: fine")
for i, (verb, why) in enumerate((("NACK", "cannot find the page"), ("NACK", "no answer from the owner"), ("ACK", "still waiting"))):
    pid = f"oq-abc12{i}"; br.factory.watch(f"FACTORY CONFIRM {pid} owner question, please review")
    br.handle(thread(f"ROY {verb} {pid} {why}", "4.5", f"4.6{i}"))
    assert br.factory.acks[pid]["state"] == verb.lower() + "ed", f"ROY {verb} {why!r}: the ack closes ({br.factory.acks[pid]})"
    assert br.roy["rq-5"]["state"] == "answered", f"ROY {verb} {why!r} does not reopen the thread's request"
br.handle(thread("ROY NACK rq-5 cannot find it", "4.5", "4.7")); assert br.roy["rq-5"]["state"] == "received", "a NACK of the thread's own request is still a nudge"
# only Roy's id can nudge
br.handle(E.EV("U0STRANGER", "nudge", channel=FROM, ts="4.3", thread_ts="4.1")); assert br.roy["rq-4"]["state"] == "eta-given"

# ---- 3 a status-type request is answered automatically: active PRs, lanes, blockers ----
clk = [30_000.0]; br, hc, slack, flags = wired(clk)
br.handle(req("r-live-1", "what is running", "5.1"))
t = [x for x in lines(slack, "5.1") if x.startswith("FACTORY OK r-live-1 ")]
assert len(t) == 1, f"answered at once, no human: {slack.posts}"
for want in ("#2077", "#2016", "lanes", "3", "blocked 2"): assert want in t[0], f"status text has {want!r}: {t[0]}"
assert br.roy["r-live-1"]["state"] == "answered" and not any(r == "inspector" and "r-live-1" in x for r, x in hc), "the inspector is not asked"
br.proto.status_fn = lambda: (_ for _ in ()).throw(RuntimeError("down"))
br.handle(req("r-live-2", "status please", "6.1")); br.flush()
assert br.roy["r-live-2"]["state"] != "answered" and any(r == "inspector" and "r-live-2" in x for r, x in hc), "no live state: it goes to the inspector as before, never an invented answer"

# a real request that only MENTIONS status is not swallowed: it wakes the inspector, and a nudge on it tells the inspector too
br.proto.status_fn = lambda: STATE      # live state IS available: the text still must not be swallowed
for i, text in enumerate(("please change the status of issue 5", "what is the status of PR 2077, can you merge it?", "read-only status check of the lanes")):
    br.handle(req(f"rq-st{i}", text, f"7{i}.1"))
    assert br.roy[f"rq-st{i}"]["state"] == "received" and any(r == "inspector" and f"id rq-st{i}" in x for r, x in hc), f"{text!r} reaches the inspector, no automatic status"
    assert not any(x.startswith("FACTORY OK rq-st") for x in lines(slack)), "no automatic status line"
br.handle(thread("nudge", "70.1", "70.2")); assert any(r == "inspector" and "ROY NUDGE" in x and "rq-st0" in x for r, x in hc), "a nudge on it is told to the inspector (not stuck)"
for text in ("status", "Status?", "what is running", "what's running?", "how is it going", "status please", "please status"):
    assert P.is_status(text), f"{text!r} is a whole status question"
for text in ("change the status of issue 5", "what is the status of PR 2077", "status of the lanes", "tell me what is running and merge PR 5"):
    assert not P.is_status(text), f"{text!r} is not"

# ---- 4 the answer text is in the posted thread line; the read-back finds it (or says NOT VERIFIED with the reason) ----
clk = [40_000.0]; br, hc, slack, flags = wired(clk); log = []; br.outlog = log.append
br.handle(req("rq-5", "check the thing", "7.1")); answer(br, "rq-5", detail="the thing is fine")
assert "FACTORY OK rq-5 the thing is fine" in lines(slack), "the answer text is in the posted thread line"
rb = br.roy["rq-5"]; assert rb["verified"].startswith("FOUND"), f"the read-back finds it: {rb.get('verified')}"
assert any("FOUND" in l for l in log), f"the log line says FOUND ({log})"
slack.lost.add(len(slack.posts)); br.handle(req("rq-6", "other", "8.1"))   # the next post (rq-6's ACK) is not found on read-back
assert br.roy["rq-6"]["verified"].startswith("NOT VERIFIED") and "not found" in br.roy["rq-6"]["verified"], br.roy["rq-6"]
slack.read_fails = True; br.handle(req("rq-7", "other 2", "9.1"))
assert br.roy["rq-7"]["verified"].startswith("NOT VERIFIED") and "missing_scope" in br.roy["rq-7"]["verified"], "a failed read says why, in the visible line"
assert len([t for t in lines(slack) if t == "FACTORY ACK rq-7"]) == 1, "a failed read does not repost (the post happened)"
assert any("NOT VERIFIED" in l for l in log), "NOT VERIFIED is in the log line too"

assert P.verify(type("B", (), {"readback": staticmethod(lambda c, ts, th: "a &amp; b &lt;c&gt;")})(), "C", ["1.1"], ["a & b <c>"]) == "FOUND 1 of 1", "Slack's HTML escapes are undone before the compare"
_rb = lambda t: type("B", (), {"readback": staticmethod(lambda c, ts, th: t)})()
assert P.verify(_rb("see <http://example.com|example.com> and <https://a.org/x>"), "C", ["1.1"], ["see example.com and https://a.org/x"]) == "FOUND 1 of 1", "#2974 Slack's link form of a bare domain reads back as the posted text"
assert P.verify(_rb("<@U1> hi <!here>"), "C", ["1.1"], ["<@U1> hi <!here>"]) == "FOUND 1 of 1", "#2974 mentions keep their brackets (owner-ask posts start with <@owner>)"
assert P.verify(_rb("see <http://example.com|example.com>"), "C", ["1.1"], ["see other.com"]).startswith("NOT VERIFIED"), "#2974 a really different text is still not verified"
assert "ok --text" in B.ROY_HEADER and "eta --reason" in B.ROY_HEADER and "blocked --reason" in B.ROY_HEADER and "no --reason" in B.ROY_HEADER, "the inspector's instruction teaches --text, eta, blocked"
assert "ETA" in IO_REFUSAL if (IO_REFUSAL := open(HERE / "slack_io.py", encoding="utf-8").read()) else False, "the reply refusal text names ETA and BLOCKED"

# ---- 5 our own request without ROY ACK in 15 min raises one alarm ----
clk = [50_000.0]; br, hc, slack, flags = wired(clk)
rid = E.old_task(br, "check", "is the page up", "inspector", "CONFIRM"); assert rid
clk[0] += 14 * 60; br.flush(); assert not [x for r, x in hc if "NO ROY ACK" in x], "no alarm before 15 min"
clk[0] += 2 * 60; br.flush()
own = [x for r, x in hc if "NO ROY ACK" in x]
assert len(own) == 1 and rid in own[0], f"ONE alarm after 15 min naming the request ({hc})"
clk[0] += 20 * 60; br.flush(); assert len([x for r, x in hc if "NO ROY ACK" in x]) == 1, "never a second alarm for the same request"
clk2 = [60_000.0]; br2, hc2, slack2, _ = wired(clk2)
r2 = E.old_task(br2, "check", "is the page up", "inspector", "CONFIRM")
br2.handle(E.EV(E.ROY, f"ROY ACK {r2}", channel=FROM, ts="11.1", bot_id="B0ROY", subtype="bot_message")); clk2[0] += 20 * 60; br2.flush()
assert not [x for r, x in hc2 if "NO ROY ACK" in x], "an acked request raises nothing"
br2.handle(E.EV(E.ROY, f"ROY NACK {r2} too big", channel=FROM, ts="11.2", bot_id="B0ROY", subtype="bot_message"))
assert br2.factory.acks[r2]["state"] == "acked", "a late NACK on an acked id changes nothing"
r3 = E.old_task(br2, "check", "second", "inspector", "CONFIRM"); br2.handle(E.EV(E.ROY, f"ROY NACK {r3} cannot do that", channel=FROM, ts="11.3", bot_id="B0ROY", subtype="bot_message"))
assert br2.factory.acks[r3]["state"] == "nacked" and br2.factory.acks[r3]["reason"] == "cannot do that", "a NACK keeps its reason on the record (answered by a changed request or this recorded reason)"

# ---- 6 a long message is split into numbered parts, each under the cap, each read back (no [cut]) ----
words = " ".join(f"word{i}" for i in range(380))      # ~2300 chars
parts = P.split_parts(words, cap=P.POST_CAP)
assert len(parts) >= 3 and all(len(p) <= P.POST_CAP for p in parts), [len(p) for p in parts]
assert parts[0].startswith(f"(1/{len(parts)}) ") and parts[-1].startswith(f"({len(parts)}/{len(parts)}) "), "numbered 1/n ... n/n"
assert " ".join(p.split(") ", 1)[1] for p in parts) == words, "nothing is lost, nothing is cut"
assert P.split_parts("short text") == ["short text"], "a short text stays one post, no numbers"
assert P.split_parts("FACTORY OK rq-9 " + words, head="FACTORY OK rq-9")[1].startswith("FACTORY OK rq-9 (2/"), "every part keeps the verb and id"
clk = [70_000.0]; br, hc, slack, flags = wired(clk)
br.handle(req("rq-8", "check the long thing", "12.1")); answer(br, "rq-8", detail=words)
got = [t for c, t, th in slack.posts if th == "12.1" and t.startswith("FACTORY OK rq-8")]
assert len(got) >= 3 and all(len(t) <= B.MAXLEN for t in got) and not any("[cut]" in t for t in got), f"long answer: numbered parts, none cut ({[len(t) for t in got]})"
assert "word379" in got[-1], "the end of the text arrives"
assert br.roy["rq-8"]["verified"] == "FOUND " + str(len(got)) + " of " + str(len(got)), f"every part is read back and FOUND: {br.roy['rq-8']['verified']}"
assert br.roy["rq-8"]["state"] == "answered"
big = P.split_parts("x " * 6000, cap=P.POST_CAP)
assert len(big) == P.MAX_PARTS and "[cut" in big[-1] and all(len(p) <= P.POST_CAP for p in big), "a text above the max parts ends with an honest cut note"
# an instant post to the dot (the inspector's long status) is split too
clk = [80_000.0]; br, hc, slack, flags = wired(clk)
assert br.outbox({"by": "inspector", "op": "instant", "topic": "dot", "text": words}) in ("posted", "queued")
top = [t for c, t, th in slack.posts if c == TO]
assert len(top) >= 3 and not any("[cut]" in t for t in top) and "word379" in top[-1], f"an instant post is split, not cut ({[len(t) for t in top]})"
assert "FACTORY ACK r-" not in "".join(top)


# ---- #2117 old dq pending expires after 6 h; a posted ANSWER/CONFIRM/STATUS/INFO <id> closes a roy_req; one-time migration ----
def dqwired(clk):
    br, hc, slack, flags = wired(clk); logs = []; br.outlog = logs.append
    if br.dot is None:
        import slack_threads as T
        br.dot = T.DotLink(br.post, E.ROY, E.BOT, br.state, clock=lambda: clk[0], cfg={"to_channel": TO, "rate_max": 5, "rate_window_s": 60, "answer_minutes": 10 ** 6}, channel=TO)
    br.state["roy_proto"]["mig2117"] = True      # the one-time cleanup is tested on its own below
    return br, hc, slack, flags, logs
nodq = lambda hc: [t for r, t in hc if t.startswith("DOT NO ROY ACK")]
clk = [200_000.0]; br, hc, slack, flags, logs = dqwired(clk)
br.dot.pending["dq-aaaaaa"] = {"ts": "9.1", "at": clk[0] - 7 * 3600}      # 7 h old, never ACKed
br.dot.pending["dq-bbbbbb"] = {"ts": "9.2", "at": clk[0] - 60}             # fresh
br.flush()
assert "dq-aaaaaa" not in br.dot.pending and "dq-aaaaaa" not in br.proto.st["own"], "a dq pending older than 6 h is dropped"
assert not nodq(hc), f"an old dq id is never counted in the alarm ({hc})"
assert len([l for l in logs if "dq-aaaaaa" in l]) == 1, f"ONE log line for the drop ({logs})"
br.flush(); assert len([l for l in logs if "dq-aaaaaa" in l]) == 1, "logged once, not every tick"
clk[0] += 16 * 60; br.flush()
assert len(nodq(hc)) == 1 and "dq-bbbbbb" in nodq(hc)[0] and "dq-aaaaaa" not in nodq(hc)[0], f"a fresh unacked id still alarms after 15 min ({hc})"
br.dot.pending["dq-cccccc"] = {"ts": "9.3", "at": clk[0] - 8 * 3600}       # a later run adds an id older than its run: never counted
br.flush(); br.proto.st["own_alarm_at"] = 0; clk[0] += 3601; br.flush()
assert not any("dq-cccccc" in t for t in nodq(hc)), "an id older than 6 h is never added to the own/alarm set"

clk = [210_000.0]; br, hc, slack, flags, logs = dqwired(clk)
for rid in ("rq-ans", "rq-cnf", "rq-sta", "rq-inf", "rq-no"): br.handle(req(rid, "need a thing", rid + ".1"))
clk[0] += 11 * 60; br.flush()
assert all(br.roy[r]["state"] == "eta-given" for r in br.roy), "all five wait with a FACTORY ETA"
for t in ("ANSWER rq-ans it is done", "CONFIRM rq-cnf yes", "STATUS rq-sta lane 3 free", "INFO rq-inf see docs", "ANSWERED rq-no x", "see ANSWER rq-no"):
    assert br.outbox({"by": "inspector", "op": "instant", "topic": "dot", "text": t}) in ("posted", "queued")
for r in ("rq-ans", "rq-cnf", "rq-sta", "rq-inf"): assert br.roy[r]["answered"] and br.roy[r]["state"] == "answered", f"{r} closed by the posted line"
assert not br.roy["rq-no"]["answered"], "only a line that STARTS with the verb and the id closes it"
br.proto.st["alarm_at"] = 0; br.proto.st["ids"] = ["rq-ans", "rq-no"]; clk[0] += 3601; br.flush()
assert alarms(hc) == [] and br.proto.st["open_n"] == 1, f"closed ids leave the count, no wake ({alarms(hc)})"

# one-time migration: old ids out, open roy_req closed from the channel history, no Slack post, logged, once
clk = [220_000.0]; br, hc, slack, flags, logs = dqwired(clk); br.state["roy_proto"].pop("mig2117")
br.handle(req("rq-old", "old", "m.1"))
br.dot.pending["dq-dddddd"] = {"ts": "9.4", "at": clk[0] - 3600}; br.proto.st["own"]["dq-dddddd"] = {"at": clk[0] - 3600, "alarmed": True}; br.proto.st["own_ids"] = ["dq-dddddd"]
br.dot.pending["dq-ffffff"] = {"ts": "9.6", "at": clk[0] + 600}; br.proto.st["own"]["dq-ffffff"] = {"at": clk[0] + 600, "alarmed": False}      # note of PR #2130: made right before the upgrade tick, still waiting for its ACK
br.history = lambda ch, limit=200: [{"ts": "1.1", "text": "STATUS rq-old all good"}] if ch == TO else []
clk[0] += 11 * 60; n = len(slack.posts); br.flush()
assert br.roy["rq-old"]["answered"], "an id already open at upgrade time is closed from the dot channel history"
assert "dq-dddddd" not in br.dot.pending and not br.proto.st["own_ids"] and list(br.proto.st["own"]) in ([], ["dq-ffffff"]), "the old dq ids are dropped"
assert "dq-ffffff" in br.dot.pending and "dq-ffffff" in br.proto.st["own"], "note of PR #2130: a fresh dq id (under 15 min old) is not dropped by the migration"
assert len(slack.posts) == n and br.proto.st["mig2117"], "no Slack post; marked done"
assert any("2117" in l and "migration" in l for l in logs), f"logged ({logs})"
logs.clear(); br.dot.pending["dq-eeeeee"] = {"ts": "9.5", "at": clk[0]}; br.flush()
assert "dq-eeeeee" in br.dot.pending and not any("migration" in l for l in logs), "the cleanup runs once"

# note of PR #2130: a refused history read is flagged ONCE and given up after 3 tries (marked done), not re-flagged every tick
clk = [220_000.0]; br, hc, slack, flags, logs = dqwired(clk); br.state["roy_proto"].pop("mig2117")
def _boom(ch, limit=200): raise RuntimeError("slack conversations.history: missing_scope")
br.history = _boom; fl0 = len(flags)
for _i in range(5): clk[0] += 11 * 60; br.flush()
assert sum(1 for f in flags[fl0:] if "migrate-history" in str(f)) == 1, f"flagged once ({flags[fl0:]})"
assert br.proto.st["mig2117"], "given up after 3 refused reads"

# ---- the real Slack read call (fake api): history for a top-level post, replies for a thread reply, None when the message is not there ----
calls = []
def fake_api(method, token, **kw):
    calls.append((method, kw))      # like Slack: a thread read returns the PARENT first, then the replies (limit counts the parent)
    if kw["channel"] != "CHAS": return {"messages": []}
    msgs = ([{"ts": kw["ts"], "text": "parent"}] if method == "conversations.replies" else []) + [{"ts": kw["oldest"], "text": "hello &amp; &lt;ok&gt;"}]
    return {"messages": msgs[:kw["limit"]]}
real_api, IO.api = IO.api, fake_api
try:
    m = IO.SlackMsgApi("xoxb-fake")
    _r = m.read; txt1 = lambda ch, ts, th=None: next((x.get("text") for x in _r(ch, ts, th) if x.get("ts") == ts), None)      # #2074 read() returns the message dicts
    class _M:
        read = staticmethod(txt1)
    m_text = _M()
    assert m_text.read("CHAS", "5.5") == "hello &amp; &lt;ok&gt;" and calls[-1][0] == "conversations.history" and calls[-1][1]["inclusive"] is True
    assert m_text.read("CHAS", "5.6", "5.5") == "hello &amp; &lt;ok&gt;" and calls[-1][0] == "conversations.replies" and calls[-1][1]["ts"] == "5.5"
    assert m.read("CHAS", "5.6", "5.5") is not None and calls[-1][1]["limit"] >= 3, "no limit that the parent message can use up"
    assert m_text.read("CNONE", "5.5") is None, "not there: None (NOT VERIFIED, message not found)"
    # note of PR #2130 (fake api for SlackMsgApi.history): one call for one page; follows next_cursor across pages; stops at the page cap
    calls.clear()
    def paged_api(method, token, **kw):
        calls.append((method, kw)); c = kw.get("cursor")
        if c is None: return {"messages": [{"ts": "3", "text": "a"}], "response_metadata": {"next_cursor": "c2"}}
        if c == "c2": return {"messages": [{"ts": "2", "text": "b"}], "response_metadata": {"next_cursor": "c3"}}
        return {"messages": [{"ts": "1", "text": "c"}], "response_metadata": {"next_cursor": ""}}
    IO.api = paged_api
    assert [x["ts"] for x in m.history("CHAS")] == ["3", "2", "1"] and all(c[0] == "conversations.history" and c[1]["channel"] == "CHAS" for c in calls) and len(calls) == 3, "history follows the cursor"
    calls.clear(); assert len(m.history("CHAS", pages=2)) == 2 and len(calls) == 2, "page cap"
finally: IO.api = real_api

# ---- the doc exists and is linked ----
doc = (HERE.parents[1] / "docs" / "agents" / "dot-protocol.md")
assert doc.exists(), "docs/agents/dot-protocol.md exists"
txt = doc.read_text(encoding="utf-8")
for w in ("FACTORY ACK", "FACTORY ETA", "nudge", "r-live-1853", "NOT VERIFIED", "(1/3)"): assert w in txt, f"the doc covers {w}"
for f in ("docs/agents/slack-bridge.md", ".claude/skills/three-repos/SKILL.md"):
    assert "dot-protocol.md" in (HERE.parents[1] / f).read_text(encoding="utf-8"), f"{f} links the protocol page"
print("OK dot_protocol")
