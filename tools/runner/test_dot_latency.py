"""#2739 Dot requests: stage times (sent, received, queued, assigned, answered), a receipt/ETA/blocked reply is not the answer, one alarm naming the holder. Fakes only.
Run: python3 tools/runner/test_dot_latency.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-dotlat-")
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import dot_latency as L, slack_bridge as B, dot_protocol as P

fails = []
def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok: fails.append(name)

def bridge():
    sent, flags, clk = [], [], [1000000.0]
    br = B.Bridge("UOWNER", lambda r, t: (sent.append((r, t)), 0)[1], flags.append, clock=lambda: clk[0], roy_id="UROY", state={})
    br.proto = P.RoyProtocol(br)
    return br, sent, flags, clk
def req(br, clk, rid, text="ROY REQUEST %s what is the status of the board"):
    br.roy[rid] = {"channel": "C1", "ts": "%.6f" % clk[0], "at": clk[0], "sent": False, "answered": False, "alarmed": False, "msg": "m"}
    L.stamp(br.roy[rid], "sent", clk[0] - 5); L.stamp(br.roy[rid], "received", clk[0])
    return br.roy[rid]

# 1 stamps: first time wins, answered only by a substantive stage
r = {}
L.stamp(r, "received", 10.0); L.stamp(r, "received", 99.0)
check("first stamp wins", r["stages"]["received"] == 10.0)
check("no answered stage = open", not L.is_answered(r))
L.stamp(r, "answered", 50.0); check("answered stage closes", L.is_answered(r))

# 2 holder by stage
check("holder bridge before queued", L.holder({"stages": {"received": 1}}) == "the bridge")
check("holder inspector when queued, not assigned", L.holder({"stages": {"received": 1, "queued": 2}}) == "the inspector")
check("holder executor once assigned", L.holder({"stages": {"received": 1, "queued": 2, "assigned": 3}}) == "the executor")

# 3 the real bridge path: receipt / ETA / blocked are not the answer; ok with text and no are
br, sent, flags, clk = bridge()
for v in ("eta", "blocked"):
    rid = "r-" + v; r = req(br, clk, rid); br.proto.answered(rid, v, "soon")
    check(f"{v} reply is not an answer", not L.is_answered(r)); check(f"{v} reply stamps assigned", "assigned" in r["stages"])
r = req(br, clk, "r-receipt"); br.proto.answered("r-receipt", "ok", "")
check("receipt-only ok is not an answer", not L.is_answered(r))
r = req(br, clk, "r-ok"); br.proto.answered("r-ok", "ok", "the board has 3 items")
check("ok with text is the answer", L.is_answered(r))
r = req(br, clk, "r-no"); br.proto.answered("r-no", "no", "refused")
check("no is the answer", L.is_answered(r))
r = req(br, clk, "r-q"); br._send_roy("r-q"); check("queued stamped when handed to the inspector", "queued" in r["stages"])

# 4 limit alarm: one alarm, names who holds it, never the text
br, sent, flags, clk = bridge(); sent.clear()
r = req(br, clk, "r-late"); br._send_roy("r-late"); sent.clear()
clk[0] += L.LIMIT_S - 1; check("no alarm before the limit", L.tick(br) == [] and not sent)
clk[0] += 2; got = L.tick(br)
check("alarm after the limit", got == ["r-late"] and len(sent) == 1)
check("alarm names the holder and the id", "the inspector" in sent[0][1] and "r-late" in sent[0][1])
clk[0] += 3600; L.tick(br); check("one alarm per request", len(sent) == 1)
r2 = req(br, clk, "r-done"); br.proto.answered("r-done", "ok", "answer text"); sent.clear(); clk[0] += L.LIMIT_S * 2
check("an answered request never alarms", "r-done" not in L.tick(br))
r3 = req(br, clk, "r-eta"); br.proto.answered("r-eta", "eta", "later"); clk[0] += L.LIMIT_S + 1
check("an ETA does not stop the alarm; holder is the executor", L.tick(br) == ["r-eta"] and "the executor" in sent[-1][1])

# 5 report: names the stage where each request waited
rep = L.report({"r-a": {"stages": {"sent": 0, "received": 5, "queued": 10, "assigned": 700, "answered": 1000}},
                "r-b": {"stages": {"sent": 0, "received": 4, "queued": 9}}}, now=5000)
check("report names the longest stage of a finished request", "r-a" in rep and "queued->assigned" in rep)
check("report names the open stage of a waiting request", "r-b" in rep and "waiting" in rep)
check("report has no text", "board" not in rep)
check("a record without stages is skipped, not a crash", isinstance(L.report({"r-x": {}}, now=1), str))

# 6 a record from before #2739 (no stages): ts = sent, at = received, state_at = answered
old = {"r-old1": {"ts": "1000.0", "at": 1010.0, "state": "answered", "state_at": 1900.0, "answered": True}, "r-old2": {"ts": "1000.0", "at": 1010.0, "state": "received", "state_at": 1010.0}}
rep = L.report(old, now=5000)
check("old answered record is reported", "r-old1: answered in 15 min" in rep)
check("old open record is reported as waiting", "r-old2: waiting" in rep and "after received" in rep)

# 7 one digest line for a burst; no proto cannot cause a false alarm
br, sent, flags, clk = bridge(); sent.clear()
for i in range(3): req(br, clk, f"r-b{i}")
clk[0] += L.LIMIT_S + 1; got = L.tick(br)
check("a burst of slow requests is one line", len(got) == 3 and len(sent) == 1 and all(f"r-b{i}" in sent[0][1] for i in range(3)))
br, sent, flags, clk = bridge(); br.proto = None; sent.clear()
r = req(br, clk, "r-np"); r["sent"] = True; br.answer("r-np", "ok", detail="the answer")
clk[0] += L.LIMIT_S * 2
check("answered without proto never alarms", L.tick(br) == [] and L.is_answered(r))

print("FAILED: " + ", ".join(fails) if fails else "all ok"); sys.exit(1 if fails else 0)
