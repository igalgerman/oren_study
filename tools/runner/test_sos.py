"""#2595: a stalled factory is an SOS: detected deterministically, handed to the orchestrator as ONE standing task re-sent every 10 min,
cleared when a lane runs; a stale poller is restarted by the watchdog by itself. Run: python3 tools/runner/test_sos.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import sos as S

MIN = 60
T0 = 1_800_000_000
sf = lambda: Path(tempfile.mkdtemp()) / "sos.json"

class IO:
    """The world the tick reads; every call is recorded."""
    def __init__(self): self.lanes, self.ready, self.starts, self.poller, self.code, self.sent, self.killed, self.logs, self.rc = 0, 3, [], None, 0, [], [], [], 0
    def send(self, t): self.sent.append(t); return self.rc
    def kill(self, pid): self.killed.append(pid)
    def log(self, t): self.logs.append(t)
def tick(io, now, f): return S.tick(now, io, f)

# --- 1. blockers (pure)
st = {}
assert S.blocker(T0, st, 0, 3, [], None, 0) is None                       # first sight: the 30 min clock only starts now
assert S.blocker(T0 + 29 * MIN, st, 0, 3, [], None, 0) is None
b = S.blocker(T0 + 30 * MIN, st, 0, 3, [], None, 0)
assert b and "30" in b and "ready" in b                                   # no lane for 30 min while ready work exists
st = {}; S.blocker(T0, st, 0, 3, [], None, 0)
assert S.blocker(T0 + 40 * MIN, st, 1, 3, [], None, 0) is None and st["idle_since"] is None   # a lane runs: the clock resets
st = {}; S.blocker(T0, st, 0, 0, [], None, 0)
assert S.blocker(T0 + 90 * MIN, st, 0, 0, [], None, 0) is None            # no ready work: idle is fine
errs = [{"at": T0 + i, "ok": False, "err": f"hc run failed rc 1 (window {i})"} for i in range(3)]
b = S.blocker(T0, {}, 1, 3, errs, None, 0)
assert b and "same error" in b and "hc run failed" in b                    # every start failing with the same error (numbers do not matter)
assert S.blocker(T0, {}, 1, 3, errs[:2], None, 0) is None                  # two are not enough
assert S.blocker(T0, {}, 1, 3, errs + [{"at": T0 + 9, "ok": True, "err": ""}], None, 0) is None   # a later success breaks the streak
assert S.blocker(T0, {}, 1, 3, errs[:2] + [{"at": 5, "ok": False, "err": "other"}], None, 0) is None
b = S.blocker(T0, {}, 1, 3, [], (4242, T0 - 100), T0 + 5)
assert b and "4242" in b and "older than the code" in b                    # poller started before the code changed
assert S.blocker(T0, {}, 1, 3, [], (4242, T0 + 10), T0 + 5) is None
# the FIRST blocker is named first (stale poller before the others)
b = S.blocker(T0, {}, 0, 3, errs, (4242, T0 - 100), T0 + 5)
assert "4242" in b and "same error" not in b

# --- 2/5. a stalled factory: raised, repeated every 10 min (not closed by a receipt), cleared when a lane starts
f, io = sf(), IO()
assert tick(io, T0, f) == "ok" and not io.sent
assert tick(io, T0 + 29 * MIN, f) == "ok" and not io.sent
assert tick(io, T0 + 30 * MIN, f) == "raised" and len(io.sent) == 1
assert "SOS" in io.sent[0] and "standing" in io.sent[0] and "ready" in io.sent[0] and "hard-stop" in io.sent[0]
assert tick(io, T0 + 35 * MIN, f) == "held" and len(io.sent) == 1          # not before 10 min
assert tick(io, T0 + 40 * MIN, f) == "repeated" and len(io.sent) == 2
assert tick(io, T0 + 50 * MIN, f) == "repeated" and len(io.sent) == 3      # again, with nobody receipting
assert "SOS" in io.sent[2]
io.lanes = 1                                                                # a lane runs and an issue started
assert tick(io, T0 + 52 * MIN, f) == "cleared" and "cleared" in io.sent[-1].lower() and len(io.sent) == 4
assert tick(io, T0 + 62 * MIN, f) == "ok" and len(io.sent) == 4            # silent after it clears
io.lanes = 0
assert tick(io, T0 + 63 * MIN, f) == "ok"                                  # a NEW stall needs its own 30 minutes
assert tick(io, T0 + 93 * MIN, f) == "raised" and len(io.sent) == 5

# a failed send is retried next tick, never counted as sent; a reload keeps the state (file)
f2, io2 = sf(), IO(); io2.rc = 1
tick(io2, T0, f2); assert tick(io2, T0 + 30 * MIN, f2) == "raised" and len(io2.sent) == 1
io2.rc = 0; assert tick(io2, T0 + 31 * MIN, f2) == "raised" and len(io2.sent) == 2
assert tick(io2, T0 + 32 * MIN, f2) == "held"

# no ready work and no blocker: an open SOS clears too
f3, io3 = sf(), IO(); tick(io3, T0, f3); tick(io3, T0 + 31 * MIN, f3); io3.ready = 0
assert tick(io3, T0 + 32 * MIN, f3) == "cleared"

# --- 4. a stale poller is restarted by the watchdog by itself, with a log line, no owner
f4, io4 = sf(), IO(); io4.lanes = 1; io4.poller = (4242, T0 - 100); io4.code = T0 + 5
assert tick(io4, T0, f4) == "raised" and io4.killed == [4242]
assert any("4242" in l and "restart" in l for l in io4.logs)
io4.poller = (5000, T0 + 60)                                                # the new poller is younger than the code
assert tick(io4, T0 + 120, f4) == "cleared" and io4.killed == [4242]       # nothing killed twice, lane runs -> cleared
io5 = IO(); io5.lanes = 1; io5.poller = (4242, T0 - 100); io5.code = T0 + 5; f5 = sf()
tick(io5, T0, f5); tick(io5, T0 + 60, f5); assert io5.killed == [4242]     # a poller that is still up after the kill: no kill loop within 30 min
tick(io5, T0 + 31 * MIN, f5); assert io5.killed == [4242, 4242]

# --- start recording (what runner.py calls)
runs = Path(tempfile.mkdtemp())
for i in range(12): S.note_start(runs, False, f"hc run failed rc {i}", now=T0 + i)
rows = S.starts(runs); assert len(rows) == 10 and rows[-1]["err"].startswith("hc run failed")
S.note_start(runs, True, now=T0 + 20); assert S.starts(runs)[-1]["ok"] is True

# lanes.py records when the poller started; poller_info reads it back
import lanes
r2 = Path(tempfile.mkdtemp()); lanes.write_state(r2, os.getpid(), {1}, T0 + 500, T0)
assert S.poller_info(r2, lambda p: True) == (os.getpid(), float(T0)) and S.poller_info(r2, lambda p: False) is None

# the watchdog wires it in
src = (Path(__file__).parent / "watchdog.py").read_text(encoding="utf-8")
assert "sos_tick" in src and "import sos" in src
print("test_sos: ok")
