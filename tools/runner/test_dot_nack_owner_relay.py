"""#2701 (reopened) a ROY ACK/NACK for a pending id that arrives as a message of the OWNER account sent through an app ("Sent using" tag: no client_msg_id,
app_id set) closes the request, so no DOT NO ROY ACK. It only closes the ack: never an owner answer, ledger entry or forward. A hand-typed owner line (client_msg_id) is unchanged. Fakes only.
Run: python3 tools/runner/test_dot_nack_owner_relay.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-nackrelay-")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import slack_bridge as B, slack_io as IO, slack_fakes as E

TO, FROM = "CTODOT01", "CFROMDOT1"
def wired(clk):
    hc = []
    conf = B.Conf("xoxb-fake", "xapp-fake", E.OWNER, "CMAIN", E.ROY, E.ROY, E.BOT, TO, FROM)
    br = IO.make_bridge(conf, send=lambda role, text: hc.append((role, text)) or 0, msgs=E.FakeSlack(), topics=E.FakeTopics(), st={}, names=E.NAMES, home=tempfile.mkdtemp(prefix="nackrelay-"), clock=lambda: clk[0])
    br.flag = lambda *a: None; br.dot_run = None
    return br, hc
alarm = lambda hc: [t for r, t in hc if "NO ROY ACK" in t]
PID = "oq-d56522667b37-356a19"
relay = lambda text, ts, thread=None: E.EV(E.OWNER, text, channel=FROM, ts=ts, app_id="A0APP", **({"thread_ts": thread} if thread else {}))

for mode in ("top-level", "thread"):
    for verb in ("NACK", "ACK"):
        clk = [70_000.0]; br, hc = wired(clk)
        br.factory.watch(f"FACTORY CONFIRM {PID} owner question, please review")
        br.handle(relay(f"ROY {verb} {PID} reason here", "20.2", "20.1" if mode == "thread" else None))
        clk[0] += 20 * 60; br.flush()
        assert br.factory.acks[PID]["state"] == verb.lower() + "ed", f"{mode} {verb}: {br.factory.acks[PID]['state']}"
        assert not alarm(hc), f"{mode} {verb}: alarm {hc}"
        assert not [t for r, t in hc if "ROY " in t and PID in t], f"{mode} {verb}: relayed line was forwarded as an owner message: {hc}"

# an unknown id changes nothing and is not an owner answer either
clk = [70_000.0]; br, hc = wired(clk)
br.handle(relay("ROY ACK oq-unknown-000001", "30.1"))
assert not br.factory.acks, "unknown id: no record created"

# hand typed by the owner (client_msg_id): as before, forwarded to the inspector, the ack stays open
clk = [70_000.0]; br, hc = wired(clk)
br.factory.watch(f"FACTORY CONFIRM {PID} owner question, please review")
br.handle(E.EV(E.OWNER, f"ROY NACK {PID} typed", channel=FROM, ts="40.1", client_msg_id="abc-123"))
assert br.factory.acks[PID]["state"] == "sent", "hand-typed owner line does not close the ack"
assert any("typed" in t for r, t in hc), "hand-typed owner line still reaches the inspector"
print("OK test_dot_nack_owner_relay")
