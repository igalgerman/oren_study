"""#5068 part 3: an abandoned or slow watchdog step names what it waited for; todo_tick reads each path once; the console model build is off the 20 s console views step.
Not run on the owner PC (imports watchdog); CI runs it. Run: python3 tools/runner/test_5068_step_waits.py"""
import os, sys, tempfile, threading, time, json
TMP = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = TMP; os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = TMP; os.environ["PRIVATE_NAMES_FILE"] = os.path.join(TMP, "none.txt"); os.environ["PRIVATE_NAMES"] = "Zzkidname"      # #876: with no names list the console tick sends nothing and returns at once
sys.argv.append("--dry-run")
import runner as R, watchdog as W, console_now as CN, owner_todo as OT

# 1. a slow real subprocess through R.run inside a step is named in the 'took' line; a stuck one in the 'abandoned' line (what it still waits for)
logs = []; W.log = logs.append; W.STEP_SLOW_S = 0
py = sys.executable
W.step("slow_probe_tick", lambda: R.run([py, "-c", "import time; time.sleep(1.2)"], timeout=30), limit=30)
line = next(m for m in logs if m.startswith("step slow_probe_tick took")); assert "slowest call " in line and "-c" in line, line
logs.clear()
W.step("stuck_probe_tick", lambda: R.run([py, "-c", "import time; time.sleep(4)"], timeout=30), limit=2)
line = next(m for m in logs if m.startswith("step stuck_probe_tick abandoned")); assert "waiting for " in line and "-c" in line, line
logs.clear()
W.step("quiet_probe_tick", lambda: time.sleep(0.2), limit=30)
line = next(m for m in logs if m.startswith("step quiet_probe_tick took")); assert "no timed call" in line, line
time.sleep(4.5)       # the abandoned thread ends

# 2. the owner to-do checks of one tick: the same path is read ONCE for any number of cards (3 or 20), a different path once each
for n in (3, 20):
    calls = []; lk = threading.Lock()
    def gh(path):
        with lk: calls.append(path)
        time.sleep(0.01); return 0, {"ok": True}
    ctx = OT.Ctx(gh=gh, cf=lambda p: (0, {}))
    ts = [threading.Thread(target=lambda: ctx.gh("repos/o/r/branches/main/protection")) for _ in range(n)]
    [t.start() for t in ts]; [t.join() for t in ts]
    for i in range(n): ctx.gh(f"repos/o/r/variables/{i % 3}")
    assert calls.count("repos/o/r/branches/main/protection") == 1 and len(calls) == 1 + 3, (n, calls)

# 3. the console model (dashboard.gather: ~25-35 gh calls) never runs inside the console views step: tick starts it in a thread and returns; it is retried after BUILD_RETRY_S, not every tick
assert CN.build_due({}, 1000.0) and not CN.build_due({"tried": 900.0}, 1000.0), "a failed / first build is tried again after BUILD_RETRY_S only"
assert not CN.build_due({"model": {}, "built": 900.0, "tried": 900.0}, 1100.0) and CN.build_due({"model": {}, "built": 100.0, "tried": 100.0}, 100.0 + CN.BUILD_EVERY_S)
started = threading.Event(); release = threading.Event()
def slow_gather(): started.set(); release.wait(10); return {"plan": {}}
import dashboard; g0 = dashboard.gather; dashboard.gather = slow_gather
CN.STATE = R.RUNS / "console_now_5068.json"
try:
    t0 = time.time()
    CN.tick(now=2000.0, c={"url": "https://x.test", "push_key": "p", "read_key": "r"}, http=lambda *a, **k: (200, {"cmds": []}), board_fn=lambda t: {}, gov_fn=lambda: "", repo="o/x")
    took = time.time() - t0
    assert started.wait(5) and took < 5, ("tick returned while the model build still runs", took)
    release.set()
    for _ in range(50):
        if CN._load().get("model") is not None: break
        time.sleep(0.1)
    assert CN._load().get("built") == 2000.0, CN._load()
    CN._save({"done": [], "tried": 2300.0})        # a tick's own save never drops the model a build wrote meanwhile
    assert CN._load().get("built") == 2000.0 and CN._load().get("tried") == 2300.0, CN._load()
finally: dashboard.gather = g0; release.set()
# 3b. a build that hangs is not joined by a second one; when it ends (or fails) the next one runs
_n = []; CN._BUILDING.acquire(); CN.build_model(1.0, lambda: _n.append(1) or {}); assert _n == [], "a second build started beside the first"
CN._BUILDING.release()
def _boom(): _n.append(1); raise SystemExit(1)
CN.build_model(2.0, _boom); CN.build_model(3.0, _boom); assert len(_n) == 2, "the lock stayed closed after a failed build"
print("ok #5068 step waits named; to-do paths once; console model off the step")
