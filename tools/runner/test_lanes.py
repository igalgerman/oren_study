"""#4798: two lanes pollers that both see one queued pick start it ONCE: lanes.take() says who removed the queue file,
only that poller runs the lane (the other would hit the issue lock and log a false 'already running'). Run: python3 tools/runner/test_lanes.py"""
import os, tempfile, threading; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import lanes as L

# take(): True only for the caller that removed the file
r0 = Path(tempfile.mkdtemp(prefix="lanes-take-"))
L.queue(r0, {"number": 5})
assert L.take(r0, 5) is True and L.take(r0, 5) is False and L.queued(r0) == []
print("ok #4798 take says who removed the pick")

# two serve() instances read the same queue before either takes it: process runs once
runs = Path(tempfile.mkdtemp(prefix="lanes-two-"))
L.queue(runs, {"number": 42})
gate, first = threading.Barrier(2, timeout=10), threading.local()
real_queued = L.queued
def queued_both_see(r):
    out = real_queued(r)
    if not getattr(first, "done", False):           # each poller's first look: both see #42 before either takes it
        first.done = True; gate.wait()
    return out
L.queued = queued_both_see
calls, done, lock = [], [], threading.Lock()
def proc(issue):
    with lock: calls.append(issue["number"])
    return "RESULT: DONE"
def poller(pid):
    L.serve(runs, proc, lambda n, r: done.append((pid, n, r)), pid=pid, alive=lambda p: p in (101, 202),
            sleep=lambda s: __import__("time").sleep(0.01), step_s=0.01, idle_s=0.2, start=lambda fn: fn())
ts = [threading.Thread(target=poller, args=(p,)) for p in (101, 202)]
for t in ts: t.start()
for t in ts: t.join(30)
L.queued = real_queued
assert not any(t.is_alive() for t in ts), "a poller never exited"
assert calls == [42], calls
assert len(done) == 1 and done[0][1:] == (42, "RESULT: DONE"), done
print("ok #4798 two pollers, one queued pick, one lane")
