"""#229: watchdog flags/lock, remote.py reload, tests never touch the live .runs. Run: python3 tools/runner/test_watchdog_guard.py"""
import os, re, subprocess, sys, tempfile, threading, time
from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"   # #325: start_pregen never launches a real pregen.js under tests
HERE = Path(__file__).resolve().parent
sys.argv.append("--dry-run"); sys.path.insert(0, str(HERE))

def wd(*args, runs):
    env = {**os.environ, "RUNNER_RUNS": str(runs)}
    return subprocess.run([sys.executable, str(HERE / "watchdog.py"), *args], capture_output=True, text=True, timeout=30, env=env)

# 3. RUNNER_RUNS moves every runner record (runner.RUNS, stats.LOG) away from tools/runner/.runs
import runner as R, stats
assert R.RUNS == Path(os.environ["RUNNER_RUNS"]), R.RUNS
assert stats.LOG == R.RUNS / "stats.jsonl", stats.LOG
# ... and every test sets it before it imports a runner module
IMPORT = re.compile(r"^\s*(import|from)\s+(runner|watchdog|owner_q|qwin|ai_observer|dashboard|trends|recover|freeze|remote|stats|observer|conflicts)\b", re.M)
for t in sorted(HERE.glob("test_*.py")):
    src = t.read_text(encoding="utf-8")
    m, s = IMPORT.search(src), src.find('os.environ["RUNNER_RUNS"]')
    assert m is None or 0 <= s < m.start(), f"{t.name}: set os.environ['RUNNER_RUNS'] to a temp dir before importing runner modules"
    o = src.find('os.environ["OREN_TEST"] = "1"')                 # #325: start_pregen never launches a real pregen.js under tests
    assert 0 <= o and (m is None or o < m.start()), f"{t.name}: set os.environ['OREN_TEST'] = '1' before importing runner modules"

# #2080: no test touches the mtime of a real tools/runner file: tests run in parallel and the watchdog loop reads every
# runner file's mtime (stamps), so one test's os.utime made another one's loop reload at a random moment. Patch W.stamps instead.
UTIME = re.compile(r"os\.utime\(\s*(W\.__file__|__file__|HERE\b|Path\(__file__)")
REALVAR = re.compile(r"^\s*(\w+)\s*=\s*(HERE\b|Path\(__file__|\w+\.__file__)", re.M)   # rp = HERE / "remote.py"; os.utime(rp, ...)
def touches_real_runner_file(src):
    return bool(UTIME.search(src)) or any(re.search(r"os\.utime\(\s*" + v + r"\b", src) for v, _ in REALVAR.findall(src))
assert touches_real_runner_file('rp = HERE / "remote.py"; st = os.stat(rp)\nos.utime(rp, (1, 1))') and not touches_real_runner_file('d = Path(tmp) / "x.py"\nos.utime(d, (1, 1))')   # the guard itself
# ... and none ends the loop by faking the process-wide time.sleep: subprocess polls with it (boot_head's git call), so under load the fake fired inside git and the loop ended before its first tick
SLEEP = re.compile(r"\bW2?\.time\.sleep\s*=")
bad = [t.name for t in sorted(HERE.glob("test_*.py")) if touches_real_runner_file(t.read_text(encoding="utf-8")) or SLEEP.search(t.read_text(encoding="utf-8"))]
assert not bad, f"#2080: these tests race under parallel runs (mtime of a real runner file, or a global time.sleep fake); patch watchdog.stamps / give watchdog its own clock (W.time = Clock(sleep)): {bad}"

# 1. --help prints usage and exits; an unknown flag exits 2; neither starts the loop
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    p = wd("--help", runs=d); assert p.returncode == 0 and "usage" in p.stdout.lower(), (p.returncode, p.stdout, p.stderr)
    p = wd("--bogus", runs=d); assert p.returncode == 2 and "usage" in p.stderr.lower(), (p.returncode, p.stderr)
    assert not (d / "watchdog.log").exists() or "watchdog started" not in (d / "watchdog.log").read_text(encoding="utf-8")
    # a second watchdog refuses while a live one holds watchdog.lock (our own pid = alive)
    (d / "watchdog.lock").write_text(f"{os.getpid()}\nwatchdog\n{time.time():.0f}")
    p = wd("--once", runs=d); assert p.returncode == 1 and "already running" in (p.stdout + p.stderr), (p.returncode, p.stdout, p.stderr)
    assert "watchdog started" not in (d / "watchdog.log").read_text(encoding="utf-8") if (d / "watchdog.log").exists() else True

# #5650: the Clock's fake sleep is only for the thread that made it; any other thread really sleeps
from loopclock import Clock   # #2080: the loop's own clock (never the global time.sleep)
faked, slept = [], []
c = Clock(faked.append)
def other():
    t0 = time.monotonic(); c.sleep(0.05); slept.append(time.monotonic() - t0)
t = threading.Thread(target=other); t.start(); t.join()
assert faked == [] and slept and slept[0] >= 0.04, ("#5650 another thread must really sleep", faked, slept)
c.sleep(7); assert faked == [7], ("#5650 the creating thread gets the fake", faked)

# 2. main() reloads a changed remote.py (and the other runner modules), before runner.py
import importlib, watchdog as W
import remote, owner_q
calls, reloaded = [], []
def tick():
    calls.append("tick")
    if calls.count("tick") == 1:   # #5650: another thread (like the pass-lock one) sleeps on the loop's clock before the loop's own first sleep
        t = threading.Thread(target=lambda: W.time.sleep(0.01), daemon=True); t.start(); t.join()
W.tick = tick; W.log = calls.append
real_reload = importlib.reload
def fake_reload(mod):
    reloaded.append(mod.__name__)
    if mod is W: return mod
    return real_reload(mod)
importlib.reload = fake_reload
base = W.stamps(); k = [0]
def stamps():                                    # #2080: "a remote.py fix was merged" = the 3rd look (loop start, 1st pass, 2nd pass) sees a newer mtime; the real files are never touched
    k[0] += 1
    return base if k[0] <= 2 else {**base, "remote.py": base["remote.py"] + 5}
real_stamps = W.stamps; W.stamps = stamps
n = [0]
def sleep(_):
    n[0] += 1
    if n[0] > 1: raise SystemExit
real_time = W.time; W.time = Clock(sleep)
try: W.main()
except SystemExit: pass
finally: importlib.reload, W.time, W.stamps = real_reload, real_time, real_stamps
assert any("remote.py" in c for c in calls if c.startswith("reloaded")), calls
assert "remote" in reloaded and "runner" in reloaded and reloaded.index("remote") < reloaded.index("runner"), reloaded   # #300: all, in dependency order
assert reloaded[-1] == "watchdog", reloaded
assert calls.count("tick") == 2, calls
assert hasattr(R.remote, "cloud")

# #1268: a frozen runner starts no model runs and sends no stopped/idle/underuse alarm; unfreeze turns it back
import freeze as FZ
ran = []
_fz = R.RUNS / "frozen"
try:
    _fz.write_text("x")
    for nm in ("check_intake", "conflicts_tick", "desks_tick", "canary_tick", "review_gap_tick", "resume_tick", "observer_tick",
               "ai_observer_tick", "nightly_tick", "alarm_tick", "usage_alarm_tick", "findwork_tick", "stuck_tick", "net_due_tick", "orch_idle_tick"):
        assert nm in W.FROZEN_SKIP, nm
        W.step(nm, lambda: ran.append(nm))
    assert ran == [], ran                                      # nothing ran while frozen
    W.step("sync_tick", lambda: ran.append("sync_tick")); assert ran == ["sync_tick"], ran   # other steps still run
    sent = []; _alarm, _st = W.alarm, W.screen_text; W.alarm = lambda *a, **k: sent.append(a); W.screen_text = lambda n: "working on it"
    try:
        W.idle_since["issue-9"] = time.time() - 3600
        W.check_windows([{"name": "issue-9", "state": "live", "status": "idle", "address": "a"}])
    finally: W.alarm, W.screen_text = _alarm, _st
    assert not [a for a in sent if a and a[0] == "STUCK"], sent   # no 'stopped' alarm while frozen
    FZ.unfreeze(R.RUNS)                                        # the switch back: the same stopped window alarms again
    sent.clear(); W.alarm, W.screen_text = (lambda *a, **k: sent.append(a)), (lambda n: "working on it")
    try: W.check_windows([{"name": "issue-9", "state": "live", "status": "idle", "address": "a"}])
    finally: W.alarm, W.screen_text = _alarm, _st
    assert [a for a in sent if a and a[0] == "STUCK"], sent
    ran.clear(); W.step("canary_tick", lambda: ran.append("canary_tick")); assert ran == ["canary_tick"], ran
finally:
    FZ.unfreeze(R.RUNS); W.idle_since.pop("issue-9", None)
print("ok watchdog guard")

# #2157: merge_ok_sweep_tick must never reach the real gh in a test run (runner.real_gh_blocked raised RuntimeError: the step crashed every pass).
# A fresh process: no earlier fake of R.gh in this file hides the real call.
r = subprocess.run([sys.executable, "-c", "import sys; sys.argv.append('--dry-run'); import watchdog as W; assert W.merge_ok_sweep_tick() is None"],
                   capture_output=True, text=True, timeout=60, cwd=str(HERE), env={**os.environ, "RUNNER_RUNS": tempfile.mkdtemp(prefix="runs-test-")})
assert r.returncode == 0, ("#2157 merge_ok_sweep_tick crashed in a test run", r.stderr[-400:])
print("ok #2157 merge_ok_sweep_tick: no crash in a test run")

# #2153: review_gap_tick must never reach the real gh in a test run either (same RuntimeError, the step crashed every pass).
r = subprocess.run([sys.executable, "-c", "import sys; sys.argv.append('--dry-run'); import watchdog as W; assert W.review_gap_tick() is None"],
                   capture_output=True, text=True, timeout=60, cwd=str(HERE), env={**os.environ, "RUNNER_RUNS": tempfile.mkdtemp(prefix="runs-test-")})
assert r.returncode == 0, ("#2153 review_gap_tick crashed in a test run", r.stderr[-400:])
print("ok #2153 review_gap_tick: no crash in a test run")

# #2156: automerge_check_tick must never reach the real gh in a test run either (same RuntimeError, the step crashed every pass).
r = subprocess.run([sys.executable, "-c", "import sys; sys.argv.append('--dry-run'); import watchdog as W; assert W.automerge_check_tick() is None"],
                   capture_output=True, text=True, timeout=60, cwd=str(HERE), env={**os.environ, "RUNNER_RUNS": tempfile.mkdtemp(prefix="runs-test-")})
assert r.returncode == 0, ("#2156 automerge_check_tick crashed in a test run", r.stderr[-400:])
print("ok #2156 automerge_check_tick: no crash in a test run")

# #2959 (PR #545): the merge-OK sweep reads the open PRs at most every MERGE_OK_SWEEP_GAP_S, not every tick.
r = subprocess.run([sys.executable, "-c", "import sys; sys.argv.append('--dry-run'); import watchdog as W; g = W.MERGE_OK_SWEEP_GAP_S; assert not W.sweep_due(100, 100 + g - 1) and W.sweep_due(100, 100 + g) and W.sweep_due(0, 1e9)"],
                   capture_output=True, text=True, timeout=60, cwd=str(HERE), env={**os.environ, "RUNNER_RUNS": tempfile.mkdtemp(prefix="runs-test-")})
assert r.returncode == 0, ("#2959 sweep_due", r.stderr[-400:])
print("ok #2959 merge-OK sweep throttle")
