#!/usr/bin/env python3
"""Owner script (#3382): clear dead local state files in the runner's .runs folder, with a zip backup first.
  --check          = dry run: lists each dead file with its age and size (names only, never content) and changes NOTHING.
  (no flags)       = zips the dead files into <private folder>/reports/ first, then removes them, and prints the undo.
  --restore <zip>  = puts the files of a backup zip back (an existing file is never overwritten).
Dead list: qwin_fails*, telegram*, pc_alarm*, remote_refused.cleared-*, old pregen*.log, integrate*.log, old dashboard*.html, credit_job* leftovers, gh_limited.*.tmp, *.bak.
Never touched: LIVE, the names live runner code still writes (credit_jobs.json/.log, pregen.log, dashboard.html, pc_alarm.json); the test scans the code for them.
Changes nothing when something is unexpected: the watchdog holds its lock, or a listed file changed in the last 3 days. Only the .runs folder is touched.
Any other flag stops with exit code 2 BEFORE any change. Done check: --check says there are no dead files.
Run from the repo root: python3 tools/owner_scripts/3382_clear_dead_runs.py [--check | --restore <zip>]"""
import argparse, fnmatch, os, sys, time, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print
ME = "tools/owner_scripts/3382_clear_dead_runs.py"
PATTERNS = ("qwin_fails*", "telegram*", "pc_alarm*", "remote_refused.cleared-*", "pregen*.log", "integrate*.log", "dashboard*.html", "credit_job*", "gh_limited.*.tmp", "*.bak")
LIVE = frozenset(("credit_jobs.json", "credit_jobs.log", "pregen.log", "dashboard.html", "pc_alarm.json"))   # still written by live code: never dead
RECENT_DAYS = 3
HOME = Path(os.environ.get("OREN_HOME") or "~/.oren/").expanduser()

def default_runs(): return Path(os.environ.get("RUNNER_RUNS") or Path(__file__).resolve().parents[1] / "runner" / ".runs")

def default_alive(pid):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
    return __import__("runner").pid_alive(pid)    # the one copy (Windows-safe)

def dead_files(runs):
    return sorted(p for p in Path(runs).iterdir() if p.is_file() and p.name not in LIVE and any(fnmatch.fnmatch(p.name, g) for g in PATTERNS))

def main(check=False, restore=None, runs=None, home=None, now=None, out=print, alive=None):
    """-> 0 done / listed / restored, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    runs = Path(runs or default_runs()); home = Path(home or HOME); now = time.time() if now is None else now
    if restore is not None: return do_restore(Path(restore), runs, out)
    if not runs.is_dir(): out("No .runs folder at %s. Nothing changed." % runs); return 1
    try:
        pid = int((runs / "watchdog.lock").read_text(encoding="utf-8").split("\n")[0].strip())
        if (alive or default_alive)(pid): out("The watchdog holds its write lock (pid %d). Try again after it stops. Nothing changed." % pid); return 1
    except (OSError, ValueError): pass
    files = dead_files(runs)
    if not files: out("No dead files. Nothing changed."); return 0
    for p in files:
        st = p.stat(); out("  %-40s %5.1f d  %8d bytes" % (p.name, (now - st.st_mtime) / 86400, st.st_size))
    fresh = [p.name for p in files if now - p.stat().st_mtime < RECENT_DAYS * 86400]
    if fresh: out("Refused: changed in the last 3 days: %s. Nothing changed." % ", ".join(fresh)); return 1
    if check: out("CHECK: would zip these %d files into %s, then remove them. Nothing changed." % (len(files), home / "reports")); return 0
    zp = home / "reports" / ("3382_dead_runs_" + time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + ".zip")
    try:
        zp.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            for p in files: z.write(p, p.name)
        with zipfile.ZipFile(zp) as z:   # #4954: an explicit check, not an assert (`python -O` drops asserts)
            if sorted(z.namelist()) != sorted(p.name for p in files) or z.testzip() is not None: raise RuntimeError("the zip does not match")
    except Exception as e:
        out("The backup failed (%s). Nothing was removed." % type(e).__name__); zp.unlink(missing_ok=True); return 1
    out("Backup: %s" % zp)
    left = []
    for p in files:
        try: p.unlink()
        except OSError: left.append(p.name)
    undo = _py.cmd(ME + ' --restore "%s"' % zp)
    if left: out("Could not remove: %s. Undo: %s" % (", ".join(left), undo)); return 2
    out("Done: %d files removed. Undo: %s" % (len(files), undo)); return 0

def do_restore(zp, runs, out):
    if not zp.is_file(): out("No such backup: %s. Nothing changed." % zp); return 1
    try:
        with zipfile.ZipFile(zp) as z:
            ns = z.namelist()
            if any(Path(n).name != n or n in ("", ".", "..") for n in ns): out("The zip has names outside the folder. Nothing changed."); return 1
            runs.mkdir(parents=True, exist_ok=True)   # #4954: a missing .runs folder is created, not a traceback
            n = 0
            for name in ns:
                if (runs / name).exists(): out("  kept the existing %s" % name); continue
                (runs / name).write_bytes(z.read(name)); n += 1
    except zipfile.BadZipFile: out("Not a valid zip. Nothing changed."); return 1
    out("Restored %d files." % n); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: list the dead files, change nothing")
    ap.add_argument("--restore", metavar="ZIP", help="put the files of a backup zip back")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, restore=a.restore))
