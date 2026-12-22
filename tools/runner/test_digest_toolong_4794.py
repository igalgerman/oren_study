"""#4794: the alarm digest never arrived: `hc send orchestrator <digest>` failed on Windows with WinError 206 (the text was too long
for the command line), the digest kept its alarms and failed again every tick. The digest message now stays below a safe length
(the rest is counted by kind in a "+N more" line, #5232), and an hc that cannot start because of 206 says "too long".
Run: python3 tools/runner/test_digest_toolong_4794.py"""
import os, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-4794-")
import runner as R
import alerts as A

# 1 a digest of 40 KB of alarm text: the sent message stays below the safe length, the rest is kept with a "+N more" line
P = Path(tempfile.mkdtemp()) / "alerts.json"
items = [f"ALARM w{i}: " + "x" * 400 for i in range(100)]      # 100 different alarms x ~400 chars = ~40 KB
assert sum(len(i) for i in items) >= 40000
A._save({"digest": {"first": 0, "items": items}}, P)
sent = []
def tell(t): sent.append(t); return 0
n = A.flush_digest(tell, now=10 * 3600, path=P, digest_h=3)
assert len(sent) == 1 and len(sent[0]) <= A.DIGEST_MAX_CHARS, len(sent[0])
assert A.DIGEST_MAX_CHARS < 8000, "far below the Windows command line limit (32767) with the hc path and the handoff marker"
assert n == 100 and "more, by kind: " in sent[0], (n, sent[0][-200:])
assert A.load(P)["digest"] == {}, "#5232: the rest is counted by kind in the same message, nothing waits for a later digest"

# 1c one single huge alarm is cut, never sent whole
P2 = Path(tempfile.mkdtemp()) / "alerts.json"
A._save({"digest": {"first": 0, "items": ["HUGE " + "y" * 50000]}}, P2)
sent.clear(); assert A.flush_digest(tell, now=10 * 3600, path=P2, digest_h=3) == 1
assert len(sent[0]) <= A.DIGEST_MAX_CHARS and A.load(P2).get("digest") == {}

# 1d a small digest is unchanged: one message, no "more" line
P3 = Path(tempfile.mkdtemp()) / "alerts.json"
A._save({"digest": {"first": 0, "items": ["SYNC: behind 12 min", "LANES: 2"]}}, P3)
sent.clear(); assert A.flush_digest(tell, now=10 * 3600, path=P3, digest_h=3) == 2
assert sent == ["ALARM DIGEST (2, #1334):\n- SYNC: behind 12 min\n- LANES: 2"], sent

# 2 rc 127 text says "too long" when the OS refuses the command line (WinError 206 / errno 206)
def too_long(argv, **kw):
    e = FileNotFoundError(2, "The filename or extension is too long", None, 206); e.errno = 206; raise e
R.subprocess.run = too_long
rc, out = R.hc_raw("send", "orchestrator", "ALARM DIGEST test")
assert rc == 127 and "too long" in out, (rc, out)
def win206(argv, **kw):          # the Windows shape: errno 2, winerror 206
    e = FileNotFoundError(2, "The filename or extension is too long"); e.winerror = 206; raise e
R.subprocess.run = win206
rc, out = R.hc_raw("send", "orchestrator", "x")
assert rc == 127 and "too long" in out, (rc, out)
def missing(argv, **kw): raise FileNotFoundError(2, "No such file or directory", argv[0])
R.subprocess.run = missing
rc, out = R.hc_raw("send", "orchestrator", "x")
assert rc == 127 and "cannot start" in out and "too long" not in out, (rc, out)
print("test_digest_toolong_4794: ok")
