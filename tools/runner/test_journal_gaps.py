#!/usr/bin/env python3
"""#3082 journal gaps after the live proof (#2756): poller exit / replacement events, what ended a stall, a queued pick is queued (not running), a long incident reason stays whole.
Synthetic data only. Seams: lanes.serve, sos.tick, lane_count._journal + journal_events.workers_view, journal_view.build/payload. Run: python3 tools/runner/test_journal_gaps.py"""
import os, sys, tempfile
TMP = tempfile.mkdtemp(prefix="jgap-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"; os.environ["OREN_HOME"] = TMP
os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import factory_journal as J, journal_events as JE, lanes as L, sos as S, lane_count as LC, journal_view as JV
fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)
T = 1_800_000_000
def evs(runs=TMP, **kw): return J.read(runs=Path(runs), **kw)

# ---- 1. a poller exit and a poller replacement each write ONE event with source, time and reason
r1 = Path(tempfile.mkdtemp()); clk = [T]
def nap(s): clk[0] += s
L.serve(r1, lambda i: "x", lambda n, r: None, pid=41, alive=lambda p: p == 41, clock=lambda: clk[0], sleep=nap, idle_s=30, start=lambda fn: fn())
ex = evs(r1, event="poller_exit")
check(len(ex) == 1 and ex[0]["source"] == "lanes" and ex[0]["detail"].get("reason", "").startswith("idle") and ex[0]["detail"].get("pid") == 41 and ex[0]["ts"] >= T + 30, "idle exit event: %r" % ex)
r2 = Path(tempfile.mkdtemp()); c2 = [T]; calls = []
L.queue(r2, {"number": 7})
def nap2(s):
    c2[0] += s
    if c2[0] == T + 10: L.request_restart(r2, 51, now=c2[0]); L.queue(r2, {"number": 8})
    if calls: raise SystemExit("stop")
    if c2[0] > T + 3000: raise SystemExit("never retired")
try: L.serve(r2, lambda i: "x", lambda n, r: None, pid=51, alive=lambda p: p == 51, clock=lambda: c2[0], sleep=nap2, idle_s=30, start=lambda fn: None, on_retire=lambda: calls.append(1) or (0, "ok"))
except SystemExit: pass
rp = evs(r2, event="poller_replaced")
check(len(rp) == 1 and rp[0]["source"] == "lanes" and "drain" in str(rp[0]["detail"].get("reason")), "replacement event: %r" % rp)

# ---- 2. a resolution event names what ended the stall
class IO:
    def __init__(self): self.lanes, self.ready, self.starts, self.poller, self.code, self.rc, self.runs = 0, 3, [], None, 0, 0, Path(TMP)
    def send(self, t): return 0
    def kill(self, p): pass
    def restart(self, p): pass
    def log(self, t): pass
io = IO(); sf = Path(tempfile.mkdtemp()) / "sos.json"
S.tick(T, io, sf); S.tick(T + 1800, io, sf)                                  # the stall opens
io.ready = 0
S.tick(T + 2400, io, sf)
res = evs(event="incident_resolved")
check(len(res) == 1 and res[0]["detail"].get("cause") in ("merge", "restart", "lane_freed", "owner", "no_ready_work"), "stall resolution names a cause: %r" % res)
JE.note(TMP, "github", "pr_merged", detail={"pr": 1}, ts=T + 3000)
JE.incident_open(TMP, "k2", "stall", "watchdog", "orchestrator", T + 2900, reason="stalled")
JE.incident_resolve(TMP, "k2", "cleared", T + 3100, cause="merge")
r = [e for e in evs(event="incident_resolved") if e["detail"].get("kind") == "stall"]
check(r and r[-1]["detail"].get("cause") == "merge", "an explicit cause is kept: %r" % r)

# ---- 3. a queued pick is shown as queued, never as a running worker, until its run starts
r3 = Path(tempfile.mkdtemp()); L.queue(r3, {"number": 21})
LC._journal(r3, T, [20, 21], [])
w = JE.workers_view(r3, T)
row = {x["task"]: x for x in w["workers"]}
check(row.get(20, {}).get("queued") in (None, False) and row.get(21, {}).get("queued") is True, "queued pick is flagged queued: %r" % w)
check(JE.lanes_view(r3, T)["actual"]["value"] == 1, "a queued pick is not counted as an actual running lane")
check([e["event"] for e in evs(r3, task=21)] == ["worker_queued"], "queued writes worker_queued, not worker_up: %r" % [e["event"] for e in evs(r3, task=21)])
L.take(r3, 21); LC._journal(r3, T + 60, [20, 21], [])
check([e["event"] for e in evs(r3, task=21)] == ["worker_queued", "worker_up"] and not JE.workers_view(r3, T + 60)["workers"][1].get("queued"), "when its run starts it is a running worker")

# ---- 4. the reason of an incident keeps its meaning in the view; routine events still go first
reason = "the lanes poller is older than the code it runs and still up 12 min after the kill"   # 85 chars, a usual cause
JE.incident_open(TMP, "k3", "sos", "sos", "orchestrator", T + 4000, reason=reason, rule="sos-stall-rule")
ev = [x for x in evs(event="incident_open") if x["detail"].get("reason", "").startswith("the lanes poller")][0]
check(ev["detail"]["reason"] == reason, "the journal keeps the whole reason: %r" % ev["detail"])
d = JV._event(ev)["d"]
check(reason in d and not d.endswith("…"), "the view shows the whole usual reason: %r" % d)
long = "R" * 130
ev2 = {**ev, "detail": {"reason": long, "kind": "sos", "rule": "r"}}
d2 = JV._event(ev2)["d"]
check(d2.startswith("reason=") and d2.endswith("…") and len(d2) <= 100, "a too long reason is still cut with an ellipsis")
print("FAILED" if fails else "ok #3082 journal gaps"); sys.exit(1 if fails else 0)
