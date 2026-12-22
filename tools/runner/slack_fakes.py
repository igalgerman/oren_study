"""Fakes for the Slack tests (fake Slack, fake topics, the bridge wired like the live process, event builders, the run loop on a fake clock). No cases, no report.
Neutral text only: dummy kid name, fake ids, no play data. (The old slack_e2e cases and their report were removed in #3370.)"""
import json, os, re, sys, tempfile, time
from pathlib import Path
os.environ.setdefault("OREN_TEST", "1"); os.environ.setdefault("RUNNER_RUNS", tempfile.mkdtemp(prefix="runs-e2e-"))
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); import utf8run   # #1111: one UTF-8 helper (no console window)
import slack_bridge as B, slack_io as IO

OWNER, ROY, DOT, BOT, DOT_CH = "U0OWNER01", "U0ROY0001", "U0DOT0001", "U0BOT0001", "CDOT"
NAMES = ["דמיון"]          # the DUMMY kid name (CLAUDE.md #791)

class FakeSlack:
    def __init__(s): s.posts = []; s.at = []; s.clock = time.time
    def post(s, ch, text, thread_ts=None): s.posts.append((ch, text, thread_ts)); s.at.append(s.clock()); return f"{len(s.posts)}.77"
class FakeTopics:
    cache, allowed = {}, ()
    def ensure(s, topic): return {"inspector": "CINS"}.get(topic, "C" + topic)
    def _check(s, topic): pass

def wired(clock=time.time, bot_id=BOT, auth=lambda: {}):
    """The bridge wired like the live process, with fakes. -> (bridge, hc messages [(role, text)], slack, alarm flags)."""
    hc, flags, slack = [], [], FakeSlack()
    def send(role, text): hc.append((role, text)); return 0
    conf = B.Conf("xoxb-fake", "xapp-fake", OWNER, "CMAIN", ROY, DOT, bot_id, DOT_CH)
    flag0 = IO._flag; IO._flag = flags.append
    br = IO.make_bridge(conf, send=send, msgs=slack, topics=FakeTopics(), st={}, names=NAMES, home=tempfile.mkdtemp(prefix="e2e-"), clock=clock, auth=auth)
    IO._flag = flag0
    slack.clock = clock; br.flag = flags.append; flags.clear()      # start-up flags (e.g. dot:ids-missing without a bot id) are not part of a case
    return br, hc, slack, flags

def EV(user, text="", channel="CMAIN", ts="1.1", **kw):
    return {"type": "events_api", "envelope_id": "E", "payload": {"event": {"type": "message", "user": user, "text": text, "channel": channel, "ts": ts, **kw}}}
def REQ(rid, text, ts, **kw): return EV(ROY, f"ROY REQUEST {rid} {text}", ts=ts, **{"channel": DOT_CH, **kw})      # #2010 the dot asks in a dot channel

# ---------- #1889: the real run loop on a fake clock (the outbox is read every OUTBOX_POLL_S), timings in fake seconds ----------
class Clk:
    def __init__(s): s.t = 100_000.0
    def __call__(s): return s.t

def drive(br, clk, outbox=(), frames=(), seconds=60, recv_s=B.OUTBOX_POLL_S):
    """Run slack_bridge.run for `seconds` fake seconds. outbox = [(t, item)], frames = [(t, envelope)], t = seconds after the start. A recv advances the clock by its timeout."""
    t0 = clk.t; box, fr = sorted(outbox, key=lambda x: x[0]), sorted(frames, key=lambda x: x[0])
    class Conn:
        def recv(s, timeout):
            clk.t += timeout
            if fr and fr[0][0] <= clk.t - t0: return json.dumps(fr.pop(0)[1])
            return None
        def send(s, text): pass
    class IO:
        def open_url(s): return "wss://fake"
        def connect(s, url): return Conn()
    def out():
        due = []
        while box and box[0][0] <= clk.t - t0: due.append(box.pop(0)[1])
        return due
    B.run(IO(), br, B.Heartbeat(Path(tempfile.mkdtemp()) / "beat", clk), sleep=lambda d: setattr(clk, "t", clk.t + 999), stop=lambda: clk.t - t0 >= seconds, outbox=out, recv_s=recv_s)

def INS(**k): return {"by": "inspector", **k}
def ROYEV(rid, text, ts, channel=DOT_CH): return EV(ROY, f"ROY REQUEST {rid} {text}", channel=channel, ts=ts, bot_id="B0ROY", subtype="bot_message")      # the real shape of the dot's post

# ---------- #5270 records saved before it: the factory starts no task, confirm or action any more, the reply handling stays ----------
def say(br, text):
    """A FACTORY line already in the dot channel (the old instant post, without the refusal)."""
    import dot_protocol
    rs = [br._realtime("dot", part) for part in dot_protocol.split_parts(text)]
    return next((x for x in rs if x not in ("posted", "queued")), "queued" if "queued" in rs else "posted")

def old_task(br, kind, text, requester, verb="TASK"):
    """An open dot task and its sent ack, as the removed FactoryTasks.create left them."""
    f = br.factory; tid = "dt-%06x" % (0xa00000 + len(f.t)); line = f"FACTORY {verb} {tid} {kind} {text}"
    br.post(br.dot_channel, line); f.watch(line); now = f.clock()
    f.t[tid] = {"kind": kind, "requester": requester, "at": now, "last": now, "state": "open", "alarmed": False}; br.save(); return tid
