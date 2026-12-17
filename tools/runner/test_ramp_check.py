"""#2250 usage-week reset ramp check: ready issues but fewer than half the lanes running 10 min after the reset -> ONE alarm (cause named).
Run: python3 tools/runner/test_ramp_check.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import ramp_check as RC

H, M = 3600, 60
RESET = 1_800_000_000
GV = {"week_reset": RESET, "n_hi": 4, "lanes": 4}
def run(now, ready, busy, lanes=4, gv=None, st=None):
    """-> (alarms [(cause, text)], new state) over a fake clock"""
    alarms = []
    new = RC.tick(now, gv or GV, (ready, busy, lanes), st or {}, alarm=lambda c, t: alarms.append((c, t)))
    return alarms, new

# before reset + 10 min: no look yet (lanes may still be starting)
a, _ = run(RESET + 9 * M, 15, 0); assert a == [], a
# the scenario: 15 ready, 0 lanes, the guard stops nothing -> exactly one alarm, cause = lanes not started
st = {}
a, st = run(RESET + 10 * M, 15, 0, st=st)
assert len(a) == 1 and a[0][0] == "lanes not started" and "15 ready" in a[0][1] and "0 of 4" in a[0][1] and "Fix:" in a[0][1], a
# later ticks inside the window: no second alarm
for k in (11, 15, 25, 30):
    a, st = run(RESET + k * M, 15, 0, st=st); assert a == [], (k, a)
# after the window: nothing
a, _ = run(RESET + 31 * M, 15, 0); assert a == []
# a busy ramp (2 of 4 lanes = half) raises no alarm
a, _ = run(RESET + 10 * M, 15, 2); assert a == [], a
a, _ = run(RESET + 20 * M, 15, 4); assert a == []
# a short queue (< 5 ready) is not a ramp failure
a, _ = run(RESET + 10 * M, 4, 0); assert a == []
# unknown live data (GitHub unreadable): no alarm
RC.tick(RESET + 10 * M, GV, None, {}, alarm=lambda *x: 1 / 0)
# cause: a guard refusal / stop
a, _ = run(RESET + 10 * M, 15, 0, gv={**GV, "stop": "week limit"}); assert a[0][0] == "guard refusal" and "week limit" in a[0][1], a
# the alarm text never edits config and never goes to the owner: it only names the cause
assert "config" not in a[0][1].lower() or "no config" in a[0][1].lower()
# the next week's reset gets its own alarm (state is per reset)
st = {}
a, st = run(RESET + 10 * M, 15, 0, st=st); assert len(a) == 1
st = RC.tick(RESET + 7 * 24 * H - M, {**GV, "week_reset": RESET + 7 * 24 * H}, None, st, alarm=None)
a, st = run(RESET + 7 * 24 * H + 10 * M, 15, 0, gv={**GV, "week_reset": RESET + 7 * 24 * H}, st=st); assert len(a) == 1
# the governor file rolls week_reset to the next week at the reset: the remembered reset still drives the check
st = RC.tick(RESET - 5 * M, {**GV, "week_reset": RESET}, (15, 0, 4), {}, alarm=lambda *x: 1 / 0)
a, st = run(RESET + 10 * M, 15, 0, gv={**GV, "week_reset": RESET + 7 * 24 * H}, st=st); assert len(a) == 1
print("ramp_check ok")
