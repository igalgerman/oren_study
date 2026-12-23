"""#5374: a pass that holds pass.lock past `pass_lock_max_min` is ended in time, also while every other watchdog step is slow, and only once.
Run: python3 tools/runner/test_pass_lock_5374.py"""
import os, subprocess, sys, tempfile, threading, time; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, runner as R

W.log = lambda *_a, **_k: None
alarms = []; W.alarm = lambda rule, *a, **k: alarms.append(rule)
LIMIT_S = float(R.CFG["pass_lock_max_min"]) * 60
LOCK = R.FileLock("pass").path; LOCK.parent.mkdir(exist_ok=True)

def hold(pid, held_s): LOCK.write_text(f"{pid}\n\n{time.time() - held_s}", encoding="utf-8")
def wait_for(cond, s=20):
    end = time.time() + s
    while not cond() and time.time() < end: time.sleep(0.02)
    return cond()
def sleeper(): return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])

import importlib.util      # a second copy of the module, as in the live watchdog: __main__ and the reloaded 'watchdog'
spec = importlib.util.spec_from_file_location("wd_copy", W.__file__); W2 = importlib.util.module_from_spec(spec); spec.loader.exec_module(W2)

# 1. two checks at the same moment: one kill, one alarm
W2.log = W.log; W2.alarm = W.alarm; alarms.clear(); kills = []
p = sleeper(); hold(p.pid, LIMIT_S + 60)
inside, go = threading.Event(), threading.Event()
def kill(pid): kills.append(pid); inside.set(); go.wait(10)
try:
    a = threading.Thread(target=lambda: W.pass_lock_tick(kill=kill)); a.start(); assert inside.wait(10)
    assert W2.pass_lock_tick(kill=kills.append) == "ok", "a second check ran while the first was ending the pass"
    go.set(); a.join(10)
    assert W2.pass_lock_tick(kill=kills.append) == "ok"
    assert kills == [p.pid] and alarms == ["PASS-LOCK"], (kills, alarms)
    # 2. a new pass that took the lock over during the kill keeps its lock
    hold(p.pid, LIMIT_S + 60)
    assert W.pass_lock_tick(kill=lambda pid: hold(os.getpid(), 0)) == "ended"
    assert (R.FileLock("pass").info() or (0,))[0] == os.getpid(), "the next pass lost its lock"
finally: p.kill(); p.wait()
print("ok a pass is ended once")

# 3. a slow step at the head of every tail group AND in the fast pass: a pass that crosses the limit is still ended (a real process, the real kill)
free = threading.Event()
def slow(): free.wait(60)
W.PASS_LOCK_EVERY_S = 0.05      # the real value is checked in 4
real_tail = W._tail_steps()
W._tail_steps = lambda: [(f"slow_{i}", slow) for i in range(W.TAIL_N)] + [(n, f if n == "pass_lock_tick" else (lambda: None)) for n, f in real_tail]
W.FAST_STEPS = (("slow_fast", slow),)
alarms.clear(); p = sleeper(); hold(p.pid, LIMIT_S - 1)
try:
    W.run_tail(); W.start_fast()
    time.sleep(0.4); assert p.poll() is None and LOCK.exists(), "ended before the limit"
    assert wait_for(lambda: p.poll() is not None and not LOCK.exists() and alarms), "a pass past the limit was not ended while the other steps were slow"
    time.sleep(0.3); assert alarms == ["PASS-LOCK"], alarms
finally: p.kill(); p.wait()
print("ok ended in time while every tail group and the fast pass are slow")

# 4. the real schedule: at least once a minute
src = open(W.__file__, encoding="utf-8").read()
ns = [l for l in src.splitlines() if l.startswith("PASS_LOCK_EVERY_S = ")]
assert len(ns) == 1 and 0 < float(ns[0].split("=")[1].split("#")[0]) <= 60, ns
assert "pass_lock_tick" not in [n for n, _ in real_tail], "the check still waits in a tail group"

# 5. a second start (also from the other copy) makes no second thread
W.start_pass_lock(); W2.start_pass_lock()
assert len([t for t in threading.enumerate() if t.name == W.PASS_LOCK_THREAD]) == 1
free.set(); W.stop_fast()
print("test_pass_lock_5374: ok")
