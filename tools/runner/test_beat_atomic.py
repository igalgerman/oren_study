"""#2027: the top repeat cause of red PR CI was test_beat reading an EMPTY watchdog.beat while a step wrote it (truncate, then write).
_beat_write must replace the file atomically: a reader polling it all the time never sees an empty or partial beat.
Run: python3 tools/runner/test_beat_atomic.py"""
import os, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
import sys, threading
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, watchdog as W

beat = R.RUNS / "watchdog.beat"
W._beat_write("x")
stop, bad = threading.Event(), []
def reader():
    while not stop.is_set():
        try: t = beat.read_text(encoding="utf-8")
        except FileNotFoundError: bad.append("missing"); continue
        if not t.isdigit(): bad.append(repr(t))
th = threading.Thread(target=reader); th.start()
for _ in range(3000): W._beat_write("")
stop.set(); th.join()
assert not bad, f"a reader saw a bad beat {len(bad)} times, e.g. {bad[:3]}"
print("ok #2027 the beat is replaced atomically (a reader never sees an empty beat)")
