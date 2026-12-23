"""#4774: the watchdog step alarm_digest_flush crashed with FileNotFoundError (subprocess.py _execute_child) when the hc (herdr CLI)
binary could not be started: runner.run() let the OSError of subprocess.run escape. A send that cannot start is a failed send (rc 127,
like a shell's 'command not found'): the digest keeps its alarms and the next tick retries.
Run: python3 tools/runner/test_hc_missing_4774.py"""
import os, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-4774-")
import runner as R
import alerts as A
import watchdog as W

MISSING = str(Path(tempfile.mkdtemp(prefix="hc-4774-")) / "no-such-hc")
R.HC = MISSING
def no_binary(argv, **kw):      # what subprocess.run raises from _execute_child when the binary is not there (the test guard blocks the real one, #2802)
    raise FileNotFoundError(2, "No such file or directory", argv[0])
R.subprocess.run = no_binary

# 1 the raw seam: an hc that cannot start returns a failed rc, it does not raise
rc, out = R.hc("send", "orchestrator", "ALARM DIGEST test")
assert rc == 127 and "cannot start" in out, (rc, out)

# 2 the crashing step itself: alarm_digest_flush = alerts.flush_digest(W._send_orch) with a held alarm
P = Path(tempfile.mkdtemp()) / "alerts.json"
A._save({"digest": {"first": 0, "items": ["SYNC: behind 12 min"]}}, P)
assert A.flush_digest(W._send_orch, now=10 * 3600, path=P, digest_h=3) == 0      # no crash, nothing counted as sent
assert A.load(P)["digest"]["items"] == ["SYNC: behind 12 min"], A.load(P)       # the failed send keeps the alarm for the next tick
print("test_hc_missing_4774: ok")
