"""#3986 a request closed in the ask registry (ask_registry.answer) is dropped from every alarm set of the bridge: no DOT NO ROY ACK, no DOT NO ANSWER;
a receipt only (ask_registry.ack) or an escalated ask changes nothing; `ROY NACK|ACK <id>: <reason>` (colon after the id) closes like without the colon. Fakes only.
Run: python3 tools/runner/test_dot_ask_closed_3986.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-askclosed-")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import slack_bridge as B, slack_io as IO, slack_fakes as E, ask_registry as AR
import dot_approve as DA; DA.CARDS_TO_DOT = True      # #5270 only a mirrored card (CONFIRM) still waits for an ack; TASK / ACTION records are closed

TO, FROM = "CTODOT01", "CFROMDOT1"
MIN = 60
def wired(clk):
    hc, noans = [], []
    conf = B.Conf("xoxb-fake", "xapp-fake", E.OWNER, "CMAIN", E.ROY, E.ROY, E.BOT, TO, FROM)
    br = IO.make_bridge(conf, send=lambda role, text: hc.append((role, text)) or 0, msgs=E.FakeSlack(), topics=E.FakeTopics(), st={}, names=E.NAMES, home=tempfile.mkdtemp(prefix="askclosed-"), clock=lambda: clk[0])
    br.flag = lambda *a: None; br.dot_run = None
    HELD.append(br); br.dot.alarm = noans.append      # the DOT NO ANSWER line, read directly (the bridge would hold it for the digest)
    return br, hc, noans
def ask(br, text="please reply"):
    assert br.outbox({"by": "inspector", "op": "dot", "text": text}) == "queued"; br.flush()
    rid = br._dot_rid; assert rid in br.dot.pending and rid in AR.load(br.home)["asks"], "the request is pending and tracked"
    return rid
HELD = []      # the bridge holds the dot alarms for a digest (#2885): read what was sent AND what is held
def noack(hc): return [t for r, t in hc if t.startswith("DOT NO ROY ACK")] + [t for t in HELD[-1].noise.st.get("alarm_hold", {}).get("items", []) if t.startswith("DOT NO ROY ACK")]
def dot_says(text, ts="30.1", **kw): return E.EV(E.ROY, text, channel=FROM, ts=ts, bot_id="B0ROY", subtype="bot_message", **kw)

# 1. control: an open request still alarms (both alarms)
clk = [100_000.0]; br, hc, noans = wired(clk); rid = ask(br)
clk[0] += 16 * MIN; br.flush(); assert len(noack(hc)) == 1 and rid in noack(hc)[0], f"open request: DOT NO ROY ACK ({hc})"
clk[0] += 241 * MIN; br.flush(); assert len(noans) == 1 and rid in noans[0], f"open request: DOT NO ANSWER ({noans})"

# 2. closed by ask_registry.answer: no DOT NO ROY ACK, no DOT NO ANSWER, gone from dot_pending and own
clk = [100_000.0]; br, hc, noans = wired(clk); rid = ask(br)
clk[0] += 16 * MIN; br.proto.st["own_alarm_at"] = clk[0] + 10 ** 6; br.flush()      # the alarm waits: the id sits in own and own_ids
assert rid in br.proto.st["own"] and rid in br.proto.st["own_ids"], "the id is queued for the alarm"
assert AR.answer(rid, home=br.home)
clk[0] += 241 * MIN; br.proto.st["own_alarm_at"] = 0; br.flush()
assert not noack(hc), f"closed ask: no DOT NO ROY ACK ({hc})"
assert not noans, f"closed ask: no DOT NO ANSWER ({noans})"
assert rid not in br.dot.pending and rid not in br.proto.st["own"] and rid not in br.proto.st["own_ids"], "dropped from pending, own and own_ids"
# closed before it was ever alarmed
clk = [100_000.0]; br, hc, noans = wired(clk); rid = ask(br); AR.answer(rid, home=br.home)
clk[0] += 241 * MIN; br.flush(); assert not noack(hc) and not noans and rid not in br.dot.pending, "closed before any alarm: nothing raised"

# 3. an id already queued for an alarm is not counted in the next alarm (own_ids, dot_collapsed)
clk = [100_000.0]; br, hc, noans = wired(clk); a, b = ask(br, "first ask"), ask(br, "second ask")
clk[0] += 16 * MIN; br.proto.st["own_alarm_at"] = clk[0] + 10 ** 6; br.flush(); assert {a, b} <= set(br.proto.st["own_ids"])
AR.answer(a, home=br.home); br.proto.st["own_alarm_at"] = 0; br.flush()
assert len(noack(hc)) == 1 and b in noack(hc)[0] and a not in noack(hc)[0] and "1 of our requests" in noack(hc)[0], f"only the open id is counted ({hc})"
br.state["dot_collapsed"] = [a, b]; br.state["dot_collapse_at"] = clk[0] - 3601; AR.answer(b, home=br.home)
br.dot.p0_open = lambda: True; br.flush()
assert not br.state.get("dot_collapsed") and not noans, f"closed ids leave the collapsed set ({br.state.get('dot_collapsed')}, {noans})"
clk = [100_000.0]; br, hc, noans = wired(clk); a, b = ask(br, "first ask"), ask(br, "second ask")
br.state["dot_collapsed"] = [a, b]; br.state["dot_collapse_at"] = clk[0] - 3601; AR.answer(a, home=br.home); br.flush()
assert noans == ["DOT NO ANSWER (#1857): 1 dot ids have no FACTORY OK/NO (one alarm per hour while a bridge P0 is open)"], f"the collapsed alarm counts only the open id ({noans})"

# 4. a receipt only, and an escalated ask, change nothing: they still alarm
for how in ("ack", "escalated"):
    clk = [100_000.0]; br, hc, noans = wired(clk); rid = ask(br)
    if how == "ack": assert AR.ack(rid, home=br.home)
    else:
        d = AR.load(br.home); d["asks"][rid]["state"] = "escalated"; AR.save(d, br.home)
    clk[0] += 16 * MIN; br.flush(); assert len(noack(hc)) == 1 and rid in noack(hc)[0], f"{how}: still DOT NO ROY ACK ({hc})"
    assert rid in br.dot.pending, f"{how}: still pending"
    clk[0] += 241 * MIN; br.flush(); assert len(noans) == 1 and rid in noans[0], f"{how}: still DOT NO ANSWER ({noans})"

# 5. a request for an owner question (oq- id; a CONFIRM card is no longer mirrored, #4467, so an ACTION stands in) closed with its card: dropped from the alarm sets, also when already queued
clk = [100_000.0]; br, hc, noans = wired(clk); pid = "oq-a0d588e98aa7-3dac0f"
br.factory.watch(f"FACTORY CONFIRM {pid} owner question, please review")
clk[0] += 16 * MIN; br.proto.st["own_alarm_at"] = clk[0] + 10 ** 6; br.flush(); assert pid in br.proto.st["own_ids"], "the request is queued for the alarm"
assert br.outbox({"by": "inspector", "op": "approval_close", "key": pid}) == "queued"
br.proto.st["own_alarm_at"] = 0; clk[0] += 241 * MIN; br.flush()
assert not noack(hc) and not [t for r, t in hc if "NO ACK" in t], f"a closed owner question raises no alarm ({hc})"
assert pid not in br.proto.st["own_ids"] and pid not in br.proto.st["own"], "dropped from own and own_ids"

# 6. `ROY NACK|ACK <id>: <reason>` (colon after the id) clears the id like the form without the colon
for verb in ("NACK", "ACK"):
    for kind in ("dq", "oq"):
        clk = [100_000.0]; br, hc, noans = wired(clk)
        if kind == "dq": rid = ask(br)
        else: rid = "oq-7dbe827576d5-1e53f4"; br.factory.watch(f"FACTORY CONFIRM {rid} owner question, please review")
        br.handle(dot_says(f"ROY {verb} {rid}: reason here"))
        clk[0] += 16 * MIN; br.flush()
        assert not noack(hc), f"{kind} {verb}: with a colon, no DOT NO ROY ACK ({hc})"
        assert (rid not in br.dot.pending) if kind == "dq" else (br.factory.acks[rid]["state"] == verb.lower() + "ed"), f"{kind} {verb}: closed ({br.dot.pending}, {br.factory.acks})"
        if kind == "dq": assert not br.dot.pending
print("OK test_dot_ask_closed_3986")
