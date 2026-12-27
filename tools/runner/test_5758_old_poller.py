"""#5758: a poller on old code is asked to stop taking work even when GitHub refuses the watchdog's reads (24 Dec: it kept starting Sonnet workers after the merge that asked for Opus).
Run: python3 tools/runner/test_5758_old_poller.py"""
import os, sys, tempfile, time; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import json
from pathlib import Path
import sos as S, lanes
import watchdog as W

runs = Path(tempfile.mkdtemp()); T0 = time.time(); me = os.getpid()

# the real tick: the issue read fails, the busy old poller is asked all the same
class Refused(Exception): pass
def no_read(): raise Refused("GitHub read refused")
W.R.RUNS = runs; W._sos_issues = no_read; W._send_orch = lambda t: 0; W.R.pid_alive = lambda p: True
lanes.write_state(runs, me, {11, 12}, T0, 1000)            # started long before the code on disk
W._sos["last"] = 0
try: W.sos_tick([], T0); raise SystemExit("the read should have failed")
except Refused: pass
assert lanes.restart_info(runs)[0] == me, "the old poller was not asked to exit"
print("ok: asked before the refused read")

# asked once: the full check later in the same tick does not ask (or journal) again
class IO:
    def __init__(self, busy): self.lanes, self.ready, self.starts, self.poller, self.code, self.asked, self.killed, self.logs = 1, 0, [], (77, 100, busy), 200, [], [], []
    def send(self, t): return 0
    def kill(self, p): self.killed.append(p)
    def restart(self, p): self.asked.append(p)
    def log(self, t): self.logs.append(t)
f = Path(tempfile.mkdtemp()) / "sos.json"; io = IO(3)
assert S.poller_tick(T0, io, f) == ["poller_restart_requested"] and S.tick(T0, io, f) == "ok" and S.poller_tick(T0 + 130, io, f) == []
assert io.asked == [77] and io.killed == [] and json.loads(f.read_text())["restart_pid"] == 77
# an idle one is stopped once
f2 = Path(tempfile.mkdtemp()) / "sos.json"; io2 = IO(0)
S.poller_tick(T0, io2, f2); S.tick(T0, io2, f2); assert io2.killed == [77] and io2.asked == []
# new code: nothing is asked, no state file is written
f3 = Path(tempfile.mkdtemp()) / "sos.json"; io3 = IO(3); io3.code = 50
assert S.poller_tick(T0, io3, f3) == [] and not f3.exists() and not io3.asked
print("ok: once per poller, never one on the new code")

# two or more retired pollers still run (#5847; was three): the working one is not asked (its replacement would find no window name), also after the same start error twice; asked once one of them ended
f4 = Path(tempfile.mkdtemp()) / "sos.json"; io4 = IO(3); io4.retired = 2
io4.starts = [{"ok": False, "err": "boom", "at": T0 - 60}, {"ok": False, "err": "boom", "at": T0 - 30}]
assert S.poller_tick(T0, io4, f4) == [] and S.poller_tick(T0 + 130, io4, f4) == [] and io4.asked == [] and io4.killed == []
assert sum("keeps taking picks" in l for l in io4.logs) == 1, io4.logs
io4.retired = 1
assert S.poller_tick(T0 + 260, io4, f4) == ["poller_restart_requested"] and io4.asked == [77]
# the real count: retired pollers that are alive, from their state files
r2 = Path(tempfile.mkdtemp())
for p in (91001, 91002, 91003, 91004): lanes.write_state(r2, p, {p}, T0, T0, retired=True)
assert S.World(0, 0, r2, lambda p: p != 91004, None, None).retired == 3
print("ok: never asked while 2 retired pollers still run")

# #5857: a busy poller asked by poller_tick, the SOS clears in the same tick: the journal says the restart ended it; one asked before the SOS opened does not count
import factory_journal as J
for asked_before, want in ((False, "restart"), (True, "no_ready_work")):
    r = Path(tempfile.mkdtemp()); f5 = r / "sos.json"; io5 = IO(3); io5.runs = r; io5.lanes, io5.ready = 0, 3
    if asked_before: S.poller_tick(T0 - 60, io5, f5)
    new, io5.code = io5.code, 50
    S.tick(T0, io5, f5); S.tick(T0 + 1800, io5, f5); assert json.loads(f5.read_text()).get("since"), "the SOS should be open"
    io5.code, io5.ready = new, 0
    assert bool(S.poller_tick(T0 + 1860, io5, f5)) != asked_before and S.tick(T0 + 1860, io5, f5) == "cleared"
    got = [e["detail"].get("cause") for e in J.read(runs=r, event="incident_resolved")]
    assert got == [want], (got, want)
print("ok: the journal keeps the restart as the cause")
