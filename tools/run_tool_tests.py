#!/usr/bin/env python3
"""Run the python tool tests in parallel and print seconds per file (#2127).

Usage: python3 tools/run_tool_tests.py [--label TEXT] [--all] [--moved DAYS] [--part i/N]
#5547: `--part i/N` runs every N-th file from the i-th (tests.yml splits the PR run into parallel parts).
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
#6465: `--moved DAYS` (nightly CI, Linux) runs every test process with the clock DAYS ahead (tools/moved_clock.py). A file that fails there is run again without the move and is
date-bound only if it then passes. Those are named in ONE `::notice title=date-bound::` annotation (tools/runner/nightly_ci_watch.py files the tasks) and the exit code stays 0;
a broken mechanism (the clock did not move) is exit 2. No time budget here: the PR run holds that.
"""
import glob, os, signal, subprocess, sys, tempfile, time, uuid
from concurrent.futures import ThreadPoolExecutor
from runner.testguard import CHILD
import moved_clock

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
# #6465: files that cannot run under a moved clock at all, each with its reason. A date-bound test is NOT such a file: it gets a task.
SKIP_MOVED = {}


def over_budget(times):
    return [path for secs, path in times if secs > FILE_BUDGET_S]


def timed_out_only(rc, secs, out):
    """#5600: True when the run failed by its time limit and nothing else: it was stopped at FILE_TIMEOUT, or it passed but took over FILE_BUDGET_S."""
    if rc: return rc == KILLED and "Traceback (most recent call last)" not in out
    return secs > FILE_BUDGET_S


def part_of(paths, part):
    """#5547: part (i, n) of the list, every n-th file from the i-th: the n parts together are the whole list. None = all of it."""
    return paths if part is None else paths[part[0] - 1::part[1]]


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


def run_one(path, env=None):
    t0 = time.time()
    # output goes to a file, not a pipe: a child that outlives the test must not keep the runner waiting
    with tempfile.TemporaryFile() as f:
        p = subprocess.Popen([sys.executable, path], stdout=f, stderr=subprocess.STDOUT, start_new_session=True,
                             env=dict(env or os.environ, **{CHILD: "1"}),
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


def moved_run(days, paths):
    """#6465: the tests with the clock `days` ahead. -> 0 (findings included), 2 = the mechanism is broken."""
    try:
        env = moved_clock.env(days)
        problem = moved_clock.check(env, days)
    except Exception as e:
        problem = str(e)
    if problem:
        print("::error title=Moved clock::the clock did not move %d days: %s" % (days, " ".join(problem.split())))
        return 2
    for path, why in SKIP_MOVED.items(): print("skipped under a moved clock: %s (%s)" % (path, why))
    paths = [p for p in paths if p.replace(os.sep, "/") not in SKIP_MOVED]
    token = uuid.uuid4().hex
    print("::stop-commands::%s" % token)      # a test's own output never becomes an annotation of this job
    found = []
    with ThreadPoolExecutor(JOBS) as ex:
        failed = []
        for path, rc, secs, out in ex.map(lambda p: run_one(p, env), paths):
            show(path, secs, out)
            if rc: failed.append(path)
        for path, rc, secs, out in ex.map(run_one, failed):
            print("again without the moved clock:", end=" ")
            show(path, secs, out)
            if rc: print("fails without the move too, not date-bound: %s" % path)
            else: found.append(path.replace(os.sep, "/")); print("DATE-BOUND (+%d days): %s" % (days, path))
    print("::%s::" % token)
    print("%d files, %d failed with the clock +%d days, %d date-bound" % (len(paths), len(failed), days, len(found)))
    print("::notice title=date-bound::offset=%d files=%s" % (days, ",".join(found)))
    return 0


def main(argv):
    label, all_files, readers, list_only = "", False, False, False
    moved, part = None, None
    argv = list(argv)
    while argv:
        a = argv.pop(0)
        if a == "--label" and argv: label = " " + argv.pop(0)
        elif a == "--all": all_files = True
        elif a == "--game-readers": readers = True
        elif a == "--list": list_only = True
        elif a == "--moved" and argv and argv[0].isdigit(): moved = int(argv.pop(0))
        elif a == "--part" and argv:
            i, _, n = argv.pop(0).partition("/")
            if not (i.isdigit() and n.isdigit() and 1 <= int(i) <= int(n)):
                print("--part takes i/N with 1 <= i <= N")
                return 2
            part = (int(i), int(n))
        else:
            print("unknown argument", a)
            return 2
    paths = part_of(files(all_files, readers), part)
    if list_only: print("\n".join(paths)); return 0
    if moved is not None: return moved_run(moved, paths)
    t0 = time.time()
    fails, times = [], []
    def record(path, rc, secs):
        times.append((secs, path))
        if rc:
            fails.append(path)
            print("FAILED%s: %s" % (label, path), flush=True)
    with ThreadPoolExecutor(JOBS) as ex:
        results = ex.map(run_one, paths)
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
