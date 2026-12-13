"""#3719: an abandoned check_lanes must stop at once (no retry sleeps, no walk over the rest of the ready list), and a slow lane check
starts a pass from the issues it has checked so far. Run: python3 tools/runner/test_lane_check_cancel.py"""
import os, sys, tempfile, threading, time; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, runner as R, remote

W.log = lambda m: None
slept, reads = [], []
remote._sleep = lambda s: slept.append(s)

def cancelled_run(argv, **k):
    reads.append(argv); return R.CANCELLED[0], R.CANCELLED[1]

# 1. a cancelled step: pr_where does not retry or sleep, and the per-issue loop ends at once
cancel = threading.Event(); cancel.set()
R.ghcache._TICK.cancel = cancel
calls = []
def read(n): calls.append(n); return remote.pr_where(n, run=cancelled_run)[0]
f = W.refuse_unreadable(read)
t0 = time.time(); ended = False
try:
    for n in range(1, 301): f(n)
except remote.StepCancelled: ended = True
assert ended, "the loop over the issues did not end"
assert time.time() - t0 < 1, "slow"
assert len(calls) <= 1 and not slept and len(reads) <= 1, (calls, slept, reads)
R.ghcache._TICK.cancel = None

# 2. a live step with slow reads: after its budget the rest of the issues are not read (not candidates), the checked ones stay
now = [0.0]
g = W.refuse_unreadable(lambda n: (now.__setitem__(0, now[0] + 2), False)[1], budget_s=10, clock=lambda: now[0])
res = [g(n) for n in range(100)]
assert res[:4] == [False] * 4 and all(res[6:]), res[:8]
assert now[0] <= 14, now[0]          # reads stop after the budget: 100 slow issues cost ~budget, not 200 s
print("ok")
