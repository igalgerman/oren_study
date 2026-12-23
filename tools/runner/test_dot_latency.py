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

# 8 #3355 who answered: `by` on each finished request, one daily line with counts and times only
br, sent, flags, clk = bridge(); sent.clear()
r = req(br, clk, "r-by1"); br.answer("r-by1", "ok", detail="the board has 3 items")
check("a plain answer is by the inspector", r.get("by") == "inspector")
r = req(br, clk, "r-by2"); br.answer("r-by2", "ok", detail="done", by="script")
check("a scripted answer records script", r.get("by") == "script")
r = req(br, clk, "r-by3"); br.answer("r-by3", "ok", detail="done", by="bogus")
check("an unknown answerer is recorded as inspector", r.get("by") == "inspector")
r = req(br, clk, "r-by4"); br.answer("r-by4", "ok", detail="x"); br.answer("r-by4", "ok", detail="y", by="worker")
check("first answerer stays", r.get("by") == "inspector")
r = req(br, clk, "r-by5"); br.answer("r-by5", "eta", "soon", by="worker")
check("an ETA is not an answer: no by", "by" not in r)
r = req(br, clk, "r-by6"); br.proto.posted("ANSWER r-by6 hello")
check("a posted answer line is recorded", r.get("by") == "inspector")

roy = {"a": {"stages": {"received": 0, "answered": 60}, "by": "script"},
       "b": {"stages": {"received": 0, "answered": 600}, "by": "worker"},
       "c": {"stages": {"received": 0, "answered": 1200}, "by": "inspector"},
       "d": {"stages": {"received": 0, "answered": 180}, "by": "answerer"},
       "e": {"stages": {"received": 0}},
       "old": {"stages": {"received": 0, "answered": 5}, "by": "script"}}
line = L.daily_line(roy, now=100000 + 1200, since=100000)
check("daily line empty window", "0 requests" in L.daily_line(roy, now=10, since=5000))
roy["old"]["stages"]["answered"] = 5; line = L.daily_line({k: v for k, v in roy.items()}, now=1300, since=10)
check("daily line counts only answered in the window", "4 requests" in line)
check("daily line share without the inspector", "75%" in line)
check("daily line median minutes", "median 6 min" in line)
check("daily line has no text", "board" not in line and "hello" not in line)

br, sent, flags, clk = bridge(); logs = []; br.outlog = logs.append
r = req(br, clk, "r-d1"); br.answer("r-d1", "ok", detail="secret words", by="script")
br.flush(); clk[0] += L.DAY_S + 1; br.flush(); n = len([x for x in logs if "dot daily" in x])
br.flush(); check("flush logs the daily line once", n == 1 and len([x for x in logs if "dot daily" in x]) == 1)
check("daily log line has no text", not any("secret words" in x for x in logs))

# 9 #4380 the real bridge loop (flush) over 5 h: ONE inspector wake per unanswered request (the 30 min slow alarm, never again at the 4 h no-answer mark),
# and no wake at all once the request has a real answer (before or after the slow alarm)
def wakes(sent, rid): return [t for r, t in sent if r == "inspector" and rid in t]
def run_hours(br, clk, h, step=600):
    for _ in range(int(h * 3600 // step)): clk[0] += step; br.flush()
br, sent, flags, clk = bridge()
req(br, clk, "r-w1"); br.flush(); sent.clear()
run_hours(br, clk, 5)
check("an unanswered request wakes the inspector once in 5 h", len(wakes(sent, "r-w1")) == 1)
br, sent, flags, clk = bridge()
req(br, clk, "r-w2"); br.flush(); sent.clear(); br.answer("r-w2", "ok", detail="the answer")
run_hours(br, clk, 5)
check("a request answered at once never wakes the inspector", wakes(sent, "r-w2") == [])
br, sent, flags, clk = bridge()
req(br, clk, "r-w3"); br.flush(); sent.clear()
clk[0] += L.LIMIT_S + 1; br.flush(); n = len(wakes(sent, "r-w3")); br.answer("r-w3", "ok", detail="the answer"); sent.clear()
run_hours(br, clk, 5)
check("slow alarm fires once, then a real answer stops every later wake", n == 1 and wakes(sent, "r-w3") == [])

# 10 #4380 how many inspector wakes the slow alarm caused in the last N days: one wake per tick send (a burst is one wake), counted from the stored alarm time
br, sent, flags, clk = bridge(); sent.clear()
for i in range(3): req(br, clk, f"r-c{i}")
clk[0] += L.LIMIT_S + 1; L.tick(br)
req(br, clk, "r-c9"); clk[0] += L.LIMIT_S + 1; L.tick(br)
check("count: two wakes for four requests", L.wake_count(br.roy, clk[0], days=7) == {"wakes": 2, "requests": 4})
check("count: an alarm older than the window is not counted", L.wake_count(br.roy, clk[0] + 8 * L.DAY_S, days=7) == {"wakes": 0, "requests": 0})
check("count: an old True flag (before #4380) is not a crash", L.wake_count({"x": {"slow_alarmed": True}}, clk[0], days=7) == {"wakes": 0, "requests": 0})

print("FAILED: " + ", ".join(fails) if fails else "all ok"); sys.exit(1 if fails else 0)
