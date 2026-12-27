"""#5527: where the time of a runner pass goes. One line when a pass starts, one when a step begins and one when it ends (duration, gh/git calls and their time),
written at once, so a pass ended at the pass.lock limit shows where it was. The file stays on this PC (.runs/pass_steps.log: issue numbers, step names and
reason codes only, no titles or text). Read it with `python3 tools/runner/pass_times.py`. Never raises on a write: the log never stops a pass."""
import contextlib, json, os, threading, time
from pathlib import Path

HERE = Path(__file__).parent
FILE = "pass_steps.log"
MAX_BYTES = 2_000_000
_clock = time.monotonic      # tests swap in a fake
_LOCK = threading.Lock()
_CALLS = [0, 0.0]            # gh/git calls of this process and their seconds
_BEGAN = [None]

def runs(): return Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")

def note(text):
    try:
        runs().mkdir(parents=True, exist_ok=True)
        with open(runs() / FILE, "a", encoding="utf-8") as f: f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} p{os.getpid()} {text}\n")
    except OSError: pass

def begin(free_gb=None):
    """The pass's first line, with the PC's free memory, CPU (the watchdog's pc.json) and disk."""
    _BEGAN[0] = _clock()
    try:
        if (runs() / FILE).stat().st_size > MAX_BYTES: os.replace(runs() / FILE, runs() / (FILE + ".1"))
    except OSError: pass
    try: pc = json.loads((runs() / "pc.json").read_text(encoding="utf-8"))["text"]
    except (OSError, ValueError, KeyError, TypeError): pc = "PC: unknown"
    note(f"start | {pc} | disk {'unknown' if free_gb is None else f'{free_gb:.1f} GB'} free")

def end(): note("end")

def age(): return 0.0 if _BEGAN[0] is None else _clock() - _BEGAN[0]      # seconds since this pass began

@contextlib.contextmanager
def step(name):
    """Not closed on a kill: the 'begin' line without its 'done' line is the step a pass was ended in."""
    note(f"begin {name}")
    t0, (n0, s0) = _clock(), _CALLS
    yield
    note(f"done {name}: {_clock() - t0:.1f} s, gh/git {_CALLS[0] - n0} calls {_CALLS[1] - s0:.1f} s")

@contextlib.contextmanager
def call(argv):
    """Around one subprocess of runner.run: gh and git are counted."""
    if not argv or Path(str(argv[0])).stem.lower() not in ("gh", "git"):
        yield; return
    t0 = _clock()
    try: yield
    finally:
        with _LOCK: _CALLS[0] += 1; _CALLS[1] += _clock() - t0
