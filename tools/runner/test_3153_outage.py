"""#3153: one GitHub gateway error (502/503/504) or timeout in a watchdog tick step makes the other steps' gh calls fail at once (any thread, ~60 s),
so a slow or failing GitHub cannot push one loop over 120 s. Run: python3 tools/runner/test_3153_outage.py"""
import os, sys, tempfile, threading, subprocess, time
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, ghauth
ghauth.token = lambda *a, **k: ""    # config.toml has the App set up: never mint (openssl) in a unit test; it would eat the patched subprocess.run

calls = []
def fake(argv, **k):
    calls.append(list(argv)); return subprocess.CompletedProcess(argv, 1, "", "gh: HTTP 503: Service Unavailable (https://api.github.com/x)")
R.subprocess.run = fake
R.OUTAGE["until"] = 0

def gh(n):
    box = {}
    def w():
        with R.tick_mode(60): box["r"] = R.run(["gh", "api", f"repos/o/r/thing{n}"])
    t = threading.Thread(target=w); t.start(); t.join(10); return box["r"]

rc, out = gh(1)
assert len(calls) == 1, calls
# another tick step (own thread, own tick state) now skips gh at once, no process started
rc, out = gh(2)
assert len(calls) == 1 and rc == 124 and "skipped" in out, (calls, rc, out)
# outside a tick (no cap) the outage never blocks
R.OUTAGE["until"] = time.time() + 60
assert R.ghcache.tick_cap() is None
R.run(["gh", "api", "repos/o/r/thing3"]); assert len(calls) == 2, calls
# after the window gh is tried again
R.OUTAGE["until"] = time.time() - 1
gh(4); assert len(calls) == 3, calls
print("OK")
