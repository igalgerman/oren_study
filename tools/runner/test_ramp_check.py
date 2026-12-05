"""#2250 usage-week reset ramp check: ready issues but fewer than half the lanes running 10 min after the reset -> ONE alarm (cause named), governor refresh.
Run: python3 tools/runner/test_ramp_check.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import ramp_check as RC

H, M = 3600, 60
RESET = 1_800_000_000
GV = {"week_reset": RESET, "n_hi": 4, "lanes": 4}
def run(now, ready, busy, lanes=4, gv=None, dec_at=None, st=None):
    """-> (alarms [(cause, text)], refreshes, new state) over a fake clock"""
    alarms, refreshes = [], []
    new = RC.tick(now, gv or GV, (ready, busy, lanes), dec_at, st or {}, alarm=lambda c, t: alarms.append((c, t)), refresh=lambda r: refreshes.append(r))
    return alarms, refreshes, new

# before reset + 10 min: no look yet (lanes may still be starting)
a, r, _ = run(RESET + 9 * M, 15, 0); assert a == [] and r == [], (a, r)
# the scenario: 15 ready, 0 lanes, decision from before the reset -> exactly one alarm + one refresh, cause = stale AI governor decision
st = {}
a, r, st = run(RESET + 10 * M, 15, 0, dec_at=RESET - 2 * H, st=st)
assert len(a) == 1 and len(r) == 1, (a, r)
assert a[0][0] == "stale AI governor decision" and "stale AI governor decision" in a[0][1] and "15 ready" in a[0][1] and "0 of 4" in a[0][1], a
# later ticks inside the window: no second alarm, no second refresh
for k in (11, 15, 25, 30):
    a, r, st = run(RESET + k * M, 15, 0, dec_at=RESET - 2 * H, st=st); assert a == [] and r == [], (k, a, r)
# after the window: nothing
a, r, _ = run(RESET + 31 * M, 15, 0, dec_at=RESET - 2 * H); assert a == [] and r == []
# a busy ramp (2 of 4 lanes = half) raises no alarm and asks for no refresh
a, r, _ = run(RESET + 10 * M, 15, 2); assert a == [] and r == [], (a, r)
a, r, _ = run(RESET + 20 * M, 15, 4); assert a == [] and r == []
# a short queue (< 5 ready) is not a ramp failure
a, r, _ = run(RESET + 10 * M, 4, 0); assert a == [] and r == []
# unknown live data (GitHub unreadable): no alarm
RC.tick(RESET + 10 * M, GV, None, None, {}, alarm=lambda *x: 1 / 0, refresh=lambda *x: 1 / 0)
# causes: a fresh decision but a guard refusal / stop; else lanes not started despite a fresh decision
a, _, _ = run(RESET + 10 * M, 15, 0, gv={**GV, "stop": "week limit"}, dec_at=RESET + 5 * M); assert a[0][0] == "guard refusal" and "week limit" in a[0][1], a
a, _, _ = run(RESET + 10 * M, 15, 1, dec_at=RESET + 5 * M); assert a[0][0] == "lanes not started" and "Fix:" in a[0][1], a
# the alarm text never edits config and never goes to the owner: it only names the cause
assert "config" not in a[0][1].lower() or "no config" in a[0][1].lower()
# the next week's reset gets its own alarm (state is per reset)
st = {}
a, _, st = run(RESET + 10 * M, 15, 0, st=st); assert len(a) == 1
st = RC.tick(RESET + 7 * 24 * H - M, {**GV, "week_reset": RESET + 7 * 24 * H}, None, None, st, alarm=None, refresh=None)
a, _, st = run(RESET + 7 * 24 * H + 10 * M, 15, 0, gv={**GV, "week_reset": RESET + 7 * 24 * H}, st=st); assert len(a) == 1
# the governor file rolls week_reset to the next week at the reset: the remembered reset still drives the check
st = RC.tick(RESET - 5 * M, {**GV, "week_reset": RESET}, (15, 0, 4), None, {}, alarm=lambda *x: 1 / 0, refresh=lambda *x: 1 / 0)
a, r, st = run(RESET + 10 * M, 15, 0, gv={**GV, "week_reset": RESET + 7 * 24 * H}, st=st); assert len(a) == 1 and len(r) == 1
print("ramp_check ok")
