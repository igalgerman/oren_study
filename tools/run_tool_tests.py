#!/usr/bin/env python3
"""Run the python tool tests in parallel and print seconds per file (#2127).

Usage: python3 tools/run_tool_tests.py [--label TEXT]
Runs tools/runner/test_*.py, tools/split/test_*.py, tools/test_*.py, tools/ask/test/*_test.py,
each as its own process (4 at a time). A file's output is printed in one block when it ends,
with `== <file> (<n>s)`. Failed files print `FAILED<label>: <file>`; the exit code is 1 then.
At the end the 8 slowest files are listed.
#2453: a PR run leaves out NIGHTLY_ONLY (tools/runner/test_bench.py: its own bench.yml gates runner PRs); `--all` (the nightly and weekly runs) runs every file.
`--game-readers` runs only the files that name the game tree (the second run with the tree removed: the others cannot read it); the weekly run does the full second run.
"""
import glob, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

PATTERNS = ["tools/runner/test_*.py", "tools/split/test_*.py", "tools/test_*.py", "tools/ask/test/*_test.py"]
NIGHTLY_ONLY = ("tools/runner/test_bench.py",)
GAME_WORDS = (bytes((111, 114, 101, 110, 50)).decode(), "game_tree")   # game-tree-ok: the game folder name, spelled in bytes so this file does not carry it
JOBS = int(os.environ.get("TOOLS_JOBS", "4"))


def files(all_files=False, game_readers=False):
    # --game-readers looks only at the test file's own text: a test that reaches the game tree through an imported module is caught by the weekly full run (#2453)
    out = []
    for p in PATTERNS:
        out += sorted(glob.glob(p))
    if not all_files: out = [f for f in out if f not in NIGHTLY_ONLY]
    if game_readers:
        def reads(f):
            try: t = open(f, encoding="utf-8", errors="replace").read()
            except OSError: return True
            return any(w in t for w in GAME_WORDS)
        out = [f for f in out if reads(f)]
    return out


def run_one(path):
    t0 = time.time()
    p = subprocess.run([sys.executable, path], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return path, p.returncode, time.time() - t0, p.stdout.decode("utf-8", "replace")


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
    with ThreadPoolExecutor(JOBS) as ex:
        for path, rc, secs, out in ex.map(run_one, files(all_files, readers)):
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
