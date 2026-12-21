"""#2701 a ROY NACK/ACK for an oq- (owner question push) id closes the request, top-level AND as a thread reply: no DOT NO ROY ACK alarm. Fakes only.
Run: python3 tools/runner/test_dot_nack_thread.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-nackthr-")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import slack_bridge as B, slack_io as IO, slack_fakes as E

TO, FROM = "CTODOT01", "CFROMDOT1"
def wired(clk):
    hc = []
    conf = B.Conf("xoxb-fake", "xapp-fake", E.OWNER, "CMAIN", E.ROY, E.ROY, E.BOT, TO, FROM)
    br = IO.make_bridge(conf, send=lambda role, text: hc.append((role, text)) or 0, msgs=E.FakeSlack(), topics=E.FakeTopics(), st={}, names=E.NAMES, home=tempfile.mkdtemp(prefix="nackthr-"), clock=lambda: clk[0])
    br.flag = lambda *a: None; br.dot_run = None
    return br, hc
def ev(text, ts, thread_ts=None):
    kw = {"thread_ts": thread_ts} if thread_ts else {}
    return E.EV(E.ROY, text, channel=FROM, ts=ts, bot_id="B0ROY", subtype="bot_message", **kw)
alarm = lambda hc: [t for r, t in hc if "NO ROY ACK" in t]

for mode in ("top-level", "thread"):
    for verb in ("NACK", "ACK"):
        clk = [70_000.0]; br, hc = wired(clk)
        pid = "oq-7dbe827576d5-1e53f4"
        br.factory.watch(f"FACTORY CONFIRM {pid} owner question, please review")
        assert pid in br.factory.acks, "the CONFIRM is watched"
        br.handle(ev(f"ROY {verb} {pid} reason here", "20.2", "20.1" if mode == "thread" else None))
        clk[0] += 20 * 60; br.flush()
        assert br.factory.acks[pid]["state"] == verb.lower() + "ed", f"{mode} {verb}: state {br.factory.acks[pid]['state']}"
        assert not alarm(hc), f"{mode} {verb}: no DOT NO ROY ACK alarm ({hc})"
print("OK test_dot_nack_thread")
