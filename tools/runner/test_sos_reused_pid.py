"""#4667: a kill record names pid AND start time; a reused pid (new start time) never matches an old kill record.
Run: python3 tools/runner/test_sos_reused_pid.py"""
import json, os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import sos as S

MIN, T0 = 60, 1_800_000_000
OLD = T0 - 3600                                   # start time of the killed poller

class IO:
    def __init__(self, poller): self.lanes, self.ready, self.starts, self.poller, self.code, self.sent, self.killed, self.restarted, self.logs, self.rc = 1, 3, [], poller, T0 + 5, [], [], [], [], 0
    def send(self, t): self.sent.append(t); return self.rc
    def kill(self, pid): self.killed.append(pid)
    def restart(self, pid): self.restarted.append(pid)
    def log(self, t): self.logs.append(t)

# 1. the tick's kill record keeps the poller start time
f = Path(tempfile.mkdtemp()) / "sos.json"; io = IO((4242, OLD, 0))
S.tick(T0, io, f); st = json.loads(f.read_text())
assert st["killed_pid"] == 4242 and st["killed_started"] == OLD, st

# 2. same pid, same start, still up after the grace: SOS (kill did not take)
kst = {"killed_pid": 4242, "killed_at": T0 - 6 * MIN, "killed_started": OLD}
b = S.blocker(T0, dict(kst), 1, 3, [], (4242, OLD, 0), T0 + 5)
assert b and "still up" in b, b
assert S.blocker(T0, dict(kst), 1, 3, [], (4242, OLD + 3, 0), T0 + 5)    # ps-derived start times jitter by seconds: still the same process

# 3. reused pid with a new start time (the poller is a new process, still older than the code): no SOS
NEW = T0 - 50
st = {"killed_pid": 4242, "killed_at": T0 - 6 * MIN, "killed_started": OLD}
assert S.blocker(T0, st, 1, 3, [], (4242, NEW, 0), T0 + 5) is None
# a legacy record without a start time cannot prove the same process: no SOS
assert S.blocker(T0, {"killed_pid": 4242, "killed_at": T0 - 6 * MIN}, 1, 3, [], (4242, OLD, 0), T0 + 5) is None

# 4. a kill record older than 2x KILL_GRACE_MIN with a different start time is dropped
st = {"killed_pid": 4242, "killed_at": T0 - 33 * 60 * MIN, "killed_started": OLD}
assert S.blocker(T0, st, 1, 3, [], (4242, NEW, 0), T0 + 5) is None
assert "killed_pid" not in st and "killed_at" not in st and "killed_started" not in st, st
st = {"killed_pid": 4242, "killed_at": T0 - 2 * S.KILL_GRACE_MIN * MIN - 1, "killed_started": OLD}
S.blocker(T0, st, 1, 3, [], (4242, NEW, T0 + 5), T0 + 5); assert "killed_pid" not in st
st = {"killed_pid": 4242, "killed_at": T0 - 2 * S.KILL_GRACE_MIN * MIN + 60, "killed_started": OLD}   # younger than 2x grace: kept
S.blocker(T0, st, 1, 3, [], (4242, NEW, 0), T0 + 5); assert st.get("killed_pid") == 4242
st = {"killed_pid": 4242, "killed_at": T0 - 33 * 60 * MIN, "killed_started": OLD}   # same start: kept (the real stuck poller stays visible)
assert S.blocker(T0, st, 1, 3, [], (4242, OLD, 0), T0 + 5) and st.get("killed_pid") == 4242

# 5. via tick: a healthy (fresh) poller on a reused pid with an old record: no SOS, record dropped
f = Path(tempfile.mkdtemp()) / "sos.json"
f.write_text(json.dumps({"killed_pid": 21116, "killed_at": T0 - 1996 * MIN, "killed_started": OLD}))
io = IO((21116, T0 + 60, 1)); io.code = T0 + 5
assert S.tick(T0 + 10 * MIN, io, f) == "ok" and not io.sent and not io.killed, io.sent
assert "killed_pid" not in json.loads(f.read_text())
# a STALE idle poller on a reused pid is killed at once (not held back by the old record's kill gap)
f = Path(tempfile.mkdtemp()) / "sos.json"
f.write_text(json.dumps({"killed_pid": 4242, "killed_at": T0 - MIN, "killed_started": OLD}))
io = IO((4242, NEW, 0)); S.tick(T0, io, f); assert io.killed == [4242] and json.loads(f.read_text())["killed_started"] == NEW
print("test_sos_reused_pid: ok")
