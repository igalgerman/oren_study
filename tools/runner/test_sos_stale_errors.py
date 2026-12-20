"""#2753: a lanes poller on old code with two identical runner errors within 15 min is restarted at once (no kill gap);
a fresh poller with the same errors is not restarted by this rule. Run: python3 tools/runner/test_sos_stale_errors.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import sos as S

MIN, T0 = 60, 1_800_000_000
E = lambda at, msg="BLOCKED: runner error: cannot import name 'x' from 'lanes' (pid 11)": {"at": at, "ok": False, "err": msg}

class IO:
    def __init__(s, poller, starts):
        s.lanes, s.ready, s.starts, s.poller, s.code, s.sent, s.killed, s.restarted, s.logs = 1, 0, starts, poller, T0, [], [], [], []
    def send(s, t): s.sent.append(t); return 0
    def kill(s, p): s.killed.append(p)
    def restart(s, p): s.restarted.append(p)
    def log(s, t): s.logs.append(t)
f = lambda: Path(tempfile.mkdtemp()) / "sos.json"
now = T0 + 20 * MIN

# pure rule: two identical errors (numbers ignored) within 15 min
assert S.err_streak([E(now - 5 * MIN, "x pid 1"), E(now - MIN, "x pid 2")], now)
assert not S.err_streak([E(now - 5 * MIN, "x"), E(now - MIN, "y")], now)                  # different errors
assert not S.err_streak([E(now - 20 * MIN), E(now - MIN)], now)                           # not within 15 min
assert not S.err_streak([E(now - MIN)], now)                                              # only one
assert not S.err_streak([E(now - 5 * MIN), {"at": now - MIN, "ok": True, "err": ""}], now)  # the last start worked

two = [E(now - 5 * MIN), E(now - MIN)]
# stale idle poller whose last kill (1 min ago) did not take: restarted again at once because of the errors
st = f(); st.write_text('{"killed_pid": 4242, "killed_at": %d, "killed_started": %d}' % (now - MIN, T0 - 100))
io = IO((4242, T0 - 100, 0), two); S.tick(now, io, st); assert io.killed == [4242], io.killed
# same without the errors: the kill gap holds (old behaviour)
st = f(); st.write_text('{"killed_pid": 4242, "killed_at": %d, "killed_started": %d}' % (now - MIN, T0 - 100))
io = IO((4242, T0 - 100, 0), []); S.tick(now, io, st); assert io.killed == [], io.killed
# stale busy poller already asked once: asked again with the errors named
st = f(); st.write_text('{"restart_pid": 4242}')
io = IO((4242, T0 - 100, 2), two); S.tick(now, io, st); assert io.restarted == [4242] and io.killed == [] and any("same start error" in l for l in io.logs), (io.restarted, io.logs)
# a FRESH poller (started after the code) with the same errors: this rule does nothing
io = IO((4242, T0 + 10, 0), two); S.tick(now, io, f()); assert io.killed == [] and io.restarted == [], (io.killed, io.restarted)
io = IO((4242, T0 + 10, 2), two); S.tick(now, io, f()); assert io.killed == [] and io.restarted == []
print("test_sos_stale_errors: ok")
