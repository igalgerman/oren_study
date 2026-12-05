#!/usr/bin/env python3
"""Run the python tool tests in parallel and print seconds per file (#2127).

Usage: python3 tools/run_tool_tests.py [--label TEXT]
Runs tools/runner/test_*.py, tools/split/test_*.py, tools/test_*.py, tools/ask/test/*_test.py,
each as its own process (4 at a time). A file's output is printed in one block when it ends,
with `== <file> (<n>s)`. Failed files print `FAILED<label>: <file>`; the exit code is 1 then.
At the end the 8 slowest files are listed. No test is skipped.
"""
import glob, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

PATTERNS = ["tools/runner/test_*.py", "tools/split/test_*.py", "tools/test_*.py", "tools/ask/test/*_test.py"]
JOBS = int(os.environ.get("TOOLS_JOBS", "4"))


def files():
    out = []
    for p in PATTERNS:
        out += sorted(glob.glob(p))
    return out


def run_one(path):
    t0 = time.time()
    p = subprocess.run([sys.executable, path], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return path, p.returncode, time.time() - t0, p.stdout.decode("utf-8", "replace")


def main(argv):
    label = ""
    if argv and argv[0] == "--label" and len(argv) > 1:
        label = " " + argv[1]
    elif argv:
        print("unknown argument", argv)
        return 2
    t0 = time.time()
    fails, times = [], []
    with ThreadPoolExecutor(JOBS) as ex:
        for path, rc, secs, out in ex.map(run_one, files()):
            print("== %s (%.1fs)" % (path, secs))
            print(out, end="" if out.endswith("\n") or not out else "\n")
            times.append((secs, path))
            if rc:
                fails.append(path)
                print("FAILED%s: %s" % (label, path))
    print("slowest files:")
    for secs, path in sorted(times, reverse=True)[:8]:
        print("  %6.1fs %s" % (secs, path))
    print("total %.0fs wall, %.0fs summed, %d files, %d failed" % (time.time() - t0, sum(s for s, _ in times), len(times), len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
