"""#2802: under OREN_TEST=1 a real hc send, a Slack API call/bridge start and a Console HTTP write are refused loudly (like the real-gh block, #1161);
a whole watchdog tick with recording fakes reaches no real channel; no detached process is left behind. Run: python3 tools/runner/test_testguard.py"""
import os, sys, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, slack_io as SI, console_mirror as CM, credit_jobs as CJ, health_act as HA, watchdog as W0, console_now as CN

def refused(fn, *a, **k):
    try: fn(*a, **k)
    except RuntimeError as e: return "#2802" in str(e)
    return False

# 1. each real channel is refused loudly
assert refused(R.hc, "send", "orchestrator", "x"), "real hc send must be blocked"
assert refused(SI.api, "chat.postMessage", "tok", channel="c", text="x"), "Slack API must be blocked"
assert refused(SI.spawn_detached, [sys.executable, "-c", "pass"], open(os.devnull, "w")), "detached start must be blocked"
assert refused(CM.http, "POST", "https://example.invalid/api/x", "k", {"a": 1}), "Console HTTP must be blocked"

for what, fn in (("credit_jobs.spawn", lambda: CJ.spawn({}, "x")), ("health_act._start_pass", HA._start_pass), ("watchdog.restart_self", W0.restart_self),
                 ("console_now.spawn_freeze", lambda: CN.Ctl().spawn_freeze())):
    try: fn()
    except RuntimeError as e: assert "#2802" in str(e) and what in str(e), (what, e)
    except Exception as e: raise AssertionError(f"{what}: not refused: {e!r}")
    else: raise AssertionError(f"{what}: a real detached start was not refused")

# 1b. #5974: a test tick started the two REAL headless claude runs that read the play log (they outlive the test): refused, nothing started
import subprocess, claude_call as CC, claude_fake as CF, game_retro as GR, game_health_weekly as GW
for M in (GR, GW):
    started = []; real = subprocess.Popen.__init__
    def spy(self, *a, **k): started.append(a or k); raise OSError("a real start")
    subprocess.Popen.__init__ = spy
    try: got = M.ask_claude("x")
    finally: subprocess.Popen.__init__ = real
    assert got[0] is False and "#5974" in got[1] and not started, (M.__name__, got, started)
    CC.RUN = CF.Fake("report")
    try: assert M.ask_claude("x") == (True, "report"), M.__name__       # a fake claude still works
    finally: CC.RUN = None

# 2. a fake still works: the guard only stops the real thing
calls = []
CM.http = lambda *a, **k: calls.append(a) or (200, {})
assert CM.http("GET", "u", "k") == (200, {}) and calls

# 3. a whole tick with recording fakes: nothing reaches a real channel (a real one would raise #2802 inside a step -> logged)
import watchdog as W
logs = []; W.log = logs.append
reached = []
import subprocess
class _P: returncode, stdout, stderr = 0, "", ""
def fake_run(cmd, *a, **k): reached.append(list(map(str, cmd))); return _P()   # a recording fake: nothing real is reached
fake_run.__module__ = "test_testguard"
subprocess.run = fake_run
W.tick()
assert any(c[0].endswith("hc") or "hc" in c[0] for c in reached), "the tick hit the recording fake"
assert not [l for l in logs if "#2802" in l], [l for l in logs if "#2802" in l]

# 4. #5547: the retry waits against GitHub (gate read, read retry, a refused PR read, a token mint) take no real time under a test: a fake gh never gets better by
# waiting, and about 1200 summed seconds of them made the tool tests (health metric F7) slow. A test that patched time.sleep still sees the real seconds.
import time, ghauth, owner_q, remote, testguard
real = time.sleep
t0 = time.monotonic()
testguard.retry_sleep(30); remote._sleep(30); owner_q.READ_SLEEP(30)
assert owner_q.gate_read.__defaults__[-1] is testguard.retry_sleep
assert time.monotonic() - t0 < 5, "a retry wait really slept under a test"
got = []; time.sleep = got.append
try: testguard.retry_sleep(7); remote._sleep(8); owner_q.READ_SLEEP(9)
finally: time.sleep = real
assert got == [7, 8, 9], f"a patched time.sleep must see the real seconds: {got}"
slept, was = [], testguard.under_test
testguard.under_test = lambda: False; time.sleep = slept.append
try: testguard.retry_sleep(3)
finally: testguard.under_test, time.sleep = was, real
assert slept == [3], f"outside a test the wait is real: {slept}"
print("OK test_testguard")
