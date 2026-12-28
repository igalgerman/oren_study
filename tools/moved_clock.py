"""#6465 the moved clock of the nightly tool tests (CI only, Linux): env() for ONE test process and its children, check() that it really moved.
Used by tools/run_tool_tests.py --moved DAYS; the shim is tools/moved_clock_shim.c (built with gcc into a new temp folder)."""
import os, subprocess, sys, tempfile, time
from pathlib import Path

SRC = Path(__file__).resolve().parent / "moved_clock_shim.c"
TOLERANCE_S = 3600
PROBES = {"python": lambda: [sys.executable, "-c", "import time; print(time.time())"], "node": lambda: ["node", "-e", "console.log(Date.now() / 1000)"]}
_built = []

def build():
    if not _built:
        out = os.path.join(tempfile.mkdtemp(prefix="moved-clock-"), "shim.so")
        r = subprocess.run(["gcc", "-shared", "-fPIC", "-O2", "-o", out, str(SRC), "-ldl", "-pthread"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode: raise RuntimeError(f"the clock shim does not build: {r.stderr.strip()[:500]}")
        _built.append(out)
    return _built[0]

def env(days):
    """os.environ with the clock moved `days` forward. Set on a test process, never on the runner itself (its time budgets stay real)."""
    return dict(os.environ, LD_PRELOAD=build(), MOVED_CLOCK_S=str(int(days) * 86400))

def check(environ, days):
    """'' when python and node started with `environ` see the date `days` ahead, else what each of them sees."""
    bad = []
    for name, cmd in PROBES.items():
        try:
            r = subprocess.run(cmd(), env=environ, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            seen = (float(r.stdout) - time.time()) / 86400
            if abs(seen - days) * 86400 > TOLERANCE_S: bad.append(f"{name} sees {seen:+.1f} days, not {days:+d}")
        except (OSError, ValueError, subprocess.SubprocessError) as e: bad.append(f"{name} could not be asked: {e!r}"[:300])
    return "; ".join(bad)
