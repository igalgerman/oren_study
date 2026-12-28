#!/usr/bin/env python3
"""Run the python tool tests in parallel and print seconds per file (#2127).

Usage: python3 tools/run_tool_tests.py [--label TEXT]
Runs tools/runner/test_*.py, tools/split/test_*.py, tools/move/test_*.py, tools/ci/test_*.py, tools/test_*.py,
each as its own process (4 at a time). A file's output is printed in one block when it ends,
with `== <file> (<n>s)`. Failed files print `FAILED<label>: <file>`; the exit code is 1 then.
At the end the 8 slowest files are listed.
#2540: a file still running after FILE_TIMEOUT seconds is stopped with its child processes and counts as failed (one hung file once doubled the CI time and stayed green).
#5547: a file over FILE_BUDGET_S seconds fails the run.
#5600: a file that fails only by one of these two time limits is run once more (alone); the second run counts. A real failure is not retried,
#5260: nor is a stopped file that had already printed a Traceback, nor any file when more than RETRY_MAX are slow (retries run one at a time; the job has its own time cap).
#2453: a PR run leaves out NIGHTLY_ONLY (tools/runner/test_bench.py: its own bench.yml gates runner PRs); `--all` (the nightly and weekly runs) runs every file.
`--game-readers` runs only the files that name the game tree (the second run with the tree removed: the others cannot read it); the weekly run does the full second run.
"""
import glob, os, signal, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from runner.testguard import CHILD

PATTERNS = ["tools/runner/test_*.py", "tools/split/test_*.py", "tools/move/test_*.py", "tools/ci/test_*.py", "tools/test_*.py"]
NIGHTLY_ONLY = ("tools/runner/test_bench.py",)
NOT_TESTS = ("tools/test_garden.py",)   # #5547: the test gardener script, named like a test; it reads GitHub and can open an issue
GAME_WORDS = (bytes((111, 114, 101, 110, 50)).decode(), "game_tree")   # game-tree-ok: the game folder name, spelled in bytes so this file does not carry it
JOBS = int(os.environ.get("TOOLS_JOBS", "4"))
FILE_TIMEOUT = int(os.environ.get("TOOLS_FILE_TIMEOUT", "300"))   # seconds; a hung file is killed here, a merely slow one fails at FILE_BUDGET_S
# #5547: a file slower than this fails the run. The usual cause is a real sleep against a fake gh: a retry wait goes through testguard.retry_sleep (no time under a test), stub any other.
FILE_BUDGET_S = 90
RETRY_MAX = 3
KILLED = "killed"     # the rc of a file stopped at FILE_TIMEOUT


def over_budget(times):
    return [path for secs, path in times if secs > FILE_BUDGET_S]


def timed_out_only(rc, secs, out):
    """#5600: True when the run failed by its time limit and nothing else: it was stopped at FILE_TIMEOUT, or it passed but took over FILE_BUDGET_S."""
    if rc: return rc == KILLED and "Traceback (most recent call last)" not in out
    return secs > FILE_BUDGET_S


def files(all_files=False, game_readers=False):
    # --game-readers looks only at the test file's own text: a test that reaches the game tree through an imported module is caught by the weekly full run (#2453)
    out = []
    for p in PATTERNS:
        out += sorted(f for f in glob.glob(p) if f.replace(os.sep, "/") not in NOT_TESTS)
    if not all_files: out = [f for f in out if f not in NIGHTLY_ONLY]
    if game_readers:
        def reads(f):
            try: t = open(f, encoding="utf-8", errors="replace").read()
            except OSError: return True
            return any(w in t for w in GAME_WORDS)
        out = [f for f in out if reads(f)]
    return out


def stop(p):
    """Kill the test and every process it started."""
    if os.name == "nt": subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        try: os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError: pass
    p.wait()


STOPPED = "\nstopped: over the %ds limit per test file\n"


def run_one(path):
    t0 = time.time()
    # output goes to a file, not a pipe: a child that outlives the test must not keep the runner waiting
    with tempfile.TemporaryFile() as f:
        p = subprocess.Popen([sys.executable, path], stdout=f, stderr=subprocess.STDOUT, start_new_session=True,
                             env=dict(os.environ, **{CHILD: "1"}),
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        note = ""
        try:
            rc = p.wait(FILE_TIMEOUT)
        except subprocess.TimeoutExpired:
            stop(p)
            rc, note = KILLED, STOPPED % FILE_TIMEOUT
        except BaseException:
            stop(p)
            raise
        f.seek(0)
        out = f.read().decode("utf-8", "replace")
    return path, rc, time.time() - t0, out + note


def show(path, secs, out):
    print("== %s (%.1fs)" % (path, secs))
    print(out, end="" if out.endswith("\n") or not out else "\n")


def main(argv):
    label, all_files, readers, list_only = "", False, False, False
    argv = list(argv)
    while argv:
        a = argv.pop(0)
        if a == "--label" and argv: label = " " + argv.pop(0)
        elif a == "--all": all_files = True
        elif a == "--game-readers": readers = True
        elif a == "--list": list_only = True
        else:
            print("unknown argument", a)
            return 2
    if list_only: print("\n".join(files(all_files, readers))); return 0
    t0 = time.time()
    fails, times = [], []
    def record(path, rc, secs):
        times.append((secs, path))
        if rc:
            fails.append(path)
            print("FAILED%s: %s" % (label, path), flush=True)
    with ThreadPoolExecutor(JOBS) as ex:
        results = ex.map(run_one, files(all_files, readers))
        slow = []
        for path, rc, secs, out in results:
            show(path, secs, out)
            if timed_out_only(rc, secs, out): slow.append((path, rc, secs))
            else: record(path, rc, secs)
    if len(slow) > RETRY_MAX:
        print("%d files failed only by their time limit: too many to run again" % len(slow))
        for s in slow: record(*s)
        slow = []
    for path, _, _ in slow:      # #5600: once more, alone (the pool is done): a busy CI machine is not a failed test
        print("RETRY%s: %s failed only by its time limit, running it once more" % (label, path))
        path, rc, secs, out = run_one(path)
        show(path, secs, out)
        record(path, rc, secs)
    print("slowest files:")
    for secs, path in sorted(times, reverse=True)[:8]:
        print("  %6.1fs %s" % (secs, path))
    for path in over_budget(times):
        if path not in fails: fails.append(path)
        print("OVER BUDGET: %s took more than %ds (FILE_BUDGET_S)" % (path, FILE_BUDGET_S))
    print("total %.0fs wall, %.0fs summed, %d files, %d failed" % (time.time() - t0, sum(s for s, _ in times), len(times), len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
