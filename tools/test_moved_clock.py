"""#6465 the nightly moved-clock run of the tool tests (tools/run_tool_tests.py --moved DAYS): child processes see the moved date, timeouts stay real,
a clock that did not move is never green, only date-bound failures are reported, and a finding does not fail the run. Run: python3 tools/test_moved_clock.py"""
import contextlib, io, os, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
if not sys.platform.startswith("linux"):
    print("test_moved_clock: skipped (the moved clock is Linux only, CI)"); sys.exit(0)
if os.environ.get("MOVED_CLOCK_S"):
    print("test_moved_clock: skipped (already under a moved clock: a second move would stack)"); sys.exit(0)
import moved_clock as M, run_tool_tests as R

NOW = int(time.time())
# a fixture that passes today and fails from 10 days on; the date is read by python, a python child, node, git and a file's mtime
LATER = f"""import os, subprocess, sys, tempfile, threading, time
limit = {NOW} + 10 * 86400
seen = [time.time(), float(subprocess.check_output([sys.executable, "-c", "import time; print(time.time())"])),
        float(subprocess.check_output(["node", "-e", "console.log(Date.now() / 1000)"])), float(subprocess.check_output(["date", "+%s"]))]
with tempfile.TemporaryDirectory() as d:
    subprocess.run(["git", "init", "-q", d], check=True)
    subprocess.run(["git", "-C", d, "-c", "user.name=a", "-c", "user.email=a@b", "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    seen.append(float(subprocess.check_output(["git", "-C", d, "log", "-1", "--format=%ct"])))
    f = os.path.join(d, "f"); open(f, "w").close()
    # one clock for now and for file times, also for a time set by hand: else every age check would look date-bound
    assert abs(os.stat(f).st_mtime - time.time()) < 60, os.stat(f).st_mtime - time.time()
    os.utime(f, (time.time() - 3600,) * 2)
    assert abs(time.time() - os.stat(f).st_mtime - 3600) < 60
    age = float(subprocess.check_output(["node", "-e", "console.log((Date.now() - require('fs').statSync(process.argv[1]).mtimeMs) / 1000)", f]))
    assert abs(age - 3600) < 60, age
t0 = time.monotonic()
time.sleep(0.2); threading.Event().wait(0.2)
try: subprocess.run(["sleep", "5"], timeout=0.2)
except subprocess.TimeoutExpired: pass
subprocess.run(["node", "-e", "setTimeout(() => 0, 200)"], check=True, timeout=30)
assert 0.6 <= time.monotonic() - t0 < 20, "durations must be real"
assert max(seen) - min(seen) < 600, seen
assert max(seen) < limit, "DATE-BOUND fixture"
"""

def tree(tmp, **files):
    (Path(tmp) / "tools").mkdir()
    for name, text in files.items(): (Path(tmp) / "tools" / f"test_{name}.py").write_text(text, encoding="utf-8")

def run(tmp, *args):
    return subprocess.run([sys.executable, str(ROOT / "tools" / "run_tool_tests.py"), *args], cwd=tmp, capture_output=True, text=True, encoding="utf-8", timeout=200)

def notice(out):
    return [l for l in out.splitlines() if l.startswith("::notice title=date-bound::")]

with tempfile.TemporaryDirectory() as tmp:
    tree(tmp, ok="print('ok')\n", bad="print('::error::from a test'); raise SystemExit(1)\n", later=LATER)
    p = run(tmp)      # the normal run does not report the later fixture
    assert p.returncode == 1 and "FAILED: tools/test_later.py" not in p.stdout and "FAILED: tools/test_bad.py" in p.stdout and not notice(p.stdout), p.stdout
    for days in (30, 90):
        p = run(tmp, "--moved", str(days))
        assert p.returncode == 0, "a finding does not fail the run\n" + p.stdout + p.stderr
        assert notice(p.stdout) == [f"::notice title=date-bound::offset={days} files=tools/test_later.py"], p.stdout      # only the third
        assert "DATE-BOUND fixture" in p.stdout
        lines = p.stdout.splitlines()      # the output of a test can never become an annotation of the job
        stop = next(i for i, l in enumerate(lines) if l.startswith("::stop-commands::")); end = lines.index("::" + lines[stop].split("::")[2] + "::")
        assert stop < lines.index("::error::from a test") < end

# a clock that did not move is never green
assert M.check(M.env(30), 30) == "", M.check(M.env(30), 30)
bad = M.check(dict(os.environ), 30); assert "python" in bad and "node" in bad, bad
real_env = M.env
M.env = lambda days: dict(os.environ)
R.files = lambda *a: ["never.py"]
R.run_one = lambda *a, **k: (_ for _ in ()).throw(AssertionError("no test may run with a clock that did not move"))
buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = R.main(["--moved", "30"])
assert rc == 2 and "::error title=Moved clock::" in buf.getvalue() and not notice(buf.getvalue()), (rc, buf.getvalue())
def broken(days): raise RuntimeError("no compiler")
M.env = broken
buf = io.StringIO()
with contextlib.redirect_stdout(buf): rc = R.main(["--moved", "30"])
assert rc == 2 and "no compiler" in buf.getvalue(), buf.getvalue()
for args in (["--moved"], ["--moved", "soon"]):
    with contextlib.redirect_stdout(io.StringIO()): assert R.main(args) == 2, args

# the nightly workflow runs both offsets over all the tool tests
wf = (ROOT / ".github/workflows/tests-nightly.yml").read_text(encoding="utf-8")
job = wf.split("\n  moved-clock:", 1)[1]
assert "offset: [30, 90]" in job and "run_tool_tests.py --all --moved ${{ matrix.offset }}" in job and "fail-fast: false" in job, job
print("test_moved_clock: ok")
