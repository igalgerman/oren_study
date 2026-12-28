"""#5527 logging: every pass writes a start line and a line per step as it ends, with duration and gh/git calls; a killed pass shows where it was; one command
prints where the time went. The log stays in .runs on the PC. Run: python3 tools/runner/test_5527_pass_log.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, subprocess, sys
from pathlib import Path
import passlog as PL, pass_times

RUNS = Path(os.environ["RUNNER_RUNS"])
CLOCK = [1000.0]; PL._clock = lambda: CLOCK[0]
def take(s): CLOCK[0] += s
(RUNS / "pc.json").write_text(json.dumps({"text": "PC: CPU 94% · RAM 11% free"}), encoding="utf-8")

PL.begin(free_gb=4.8)
with PL.step("list"):
    with PL.call(["gh", "issue", "list"]): take(7)
    with PL.call(["git", "ls-remote"]): take(2)
    with PL.call(["tasklist"]): take(1)
text = (RUNS / PL.FILE).read_text(encoding="utf-8")
assert "start" in text.splitlines()[0] and "CPU 94%" in text and "RAM 11% free" in text and "disk 4.8 GB" in text, text
assert "list: 10.0 s, gh/git 2 calls 9.0 s" in text, text
PL.note("lanes: 12 allowed, 3 busy, 9 free")
PL.end()

# a killed pass: the step began and never ended
PL.begin(free_gb=1)
with PL.step("list"): pass
killed = PL.step("fill #7"); killed.__enter__()
out = subprocess.run([sys.executable, str(Path(PL.__file__).with_name("pass_times.py"))], capture_output=True, text=True, encoding="utf-8", env=dict(os.environ))
assert out.returncode == 0, out.stderr
assert "list 10.0 s (2 calls 9.0 s)" in out.stdout and "NOT FINISHED in step 'fill #7'" in out.stdout, out.stdout
assert pass_times.stuck_step(RUNS) == "last pass not finished, in step 'fill #7'", pass_times.stuck_step(RUNS)

# a log that grows is rotated; a write error never stops a pass
PL.MAX_BYTES = 10; PL.begin(free_gb=1)
assert (RUNS / (PL.FILE + ".1")).exists()
print("ok #5527 pass log")
