#!/usr/bin/env python3
"""Owner script: restart the watchdog, the runner (lanes poller) and the Slack bridge on the new main code (#1881, #1486, #1673). Agents never run it.
Rules: backup first (outside the repo, path printed); change nothing if something is unexpected; the undo is printed.
  Stops ONLY the three named processes, by the pid each one writes itself (never by a command-line pattern):
    watchdog  = .runs/watchdog.lock (line 1)   runner = .runs/lanes.json "pid"   Slack bridge = .runs/slack_bridge.beat "pid"
  Changes nothing and says why if: a tracked file is changed (untracked files do not count), behind origin/main, or a live pid cannot be identified (not that process).
  --check  = dry run: changes NOTHING (no process, file or backup) and prints what it would stop and start.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Run from the repo root: python3 tools/owner_scripts/1881_restart_all.py [--check]"""
import argparse, json, os, shutil, signal, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print

# name -> (state file under .runs, how to read the pid, script of the process, args to start it)
PROCS = {
    "watchdog": ("watchdog.lock", "lock", "watchdog.py", []),
    "runner": ("lanes.json", "json", "runner.py", ["--lanes"]),
    "slack bridge": ("slack_bridge.beat", "json", "slack_io.py", ["run"]),
}

def git(root, *a):
    p = subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True, encoding="utf-8", timeout=60)
    return p.returncode, p.stdout.strip()

IS_NT = os.name == "nt"          # the owner's PC is Windows; the tests flip this to walk the Windows path on Linux
NO_WINDOW, NEW_GROUP = 0x08000000, 0x00000200      # as slack_io.start

def _run(cmd, timeout=30):
    """-> (rc, stdout); never raises. Used for the Windows tools (tasklist, powershell, taskkill); the tests swap it."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW if IS_NT else 0)
        return p.returncode, p.stdout
    except (OSError, subprocess.SubprocessError): return 1, ""

def alive(pid):
    """Windows: tasklist like runner.pid_alive. os.kill(pid, 0) would TERMINATE the process there, so it is never called on Windows."""
    if IS_NT:
        return f" {int(pid)} " in _run(["tasklist", "/FI", f"PID eq {int(pid)}", "/NH"])[1]
    try: os.kill(pid, 0); return True
    except PermissionError: return True
    except OSError: return False

def cmdline(pid):
    """-> the process command line as one string, or None when it cannot be read (then it cannot be identified)."""
    if IS_NT:
        rc, out = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine"], timeout=60)
        return out.strip() if rc == 0 and out.strip() else None
    try: return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
    except OSError: return None

def read_pid(runs, name):
    f, kind, _, _ = PROCS[name]
    try: txt = (runs / f).read_text(encoding="utf-8")
    except OSError: return None
    try: return int(txt.split("\n")[0].strip()) if kind == "lock" else int(json.loads(txt).get("pid") or 0) or None
    except (ValueError, AttributeError): return -1       # a file we cannot read = unexpected

def survey(root, runs, remote=None):
    """-> (problems, pids). problems: why nothing may change; pids: name -> pid of a LIVE, identified process (or None when not running)."""
    bad, pids = [], {}
    rc, out = git(root, "status", "--porcelain", "--untracked-files=no")     # #2432: only tracked changes are dirty (generated untracked files do not block)
    if rc: bad.append("cannot read git status of this checkout")
    elif out: bad.append("the checkout is dirty (uncommitted changes): " + ", ".join(l.split(None, 1)[-1] for l in out.splitlines()))
    if remote is None:
        rc, out = git(root, "ls-remote", "origin", "refs/heads/main")      # read-only, writes no ref (so --check changes nothing)
        remote = out.split()[0] if rc == 0 and out else None
    if not remote: bad.append("cannot read origin main")
    else:
        if git(root, "cat-file", "-e", remote + "^{commit}")[0] or git(root, "merge-base", "--is-ancestor", remote, "HEAD")[0]:
            bad.append("the checkout is behind origin main (git pull first)")
    for name, (_, _, script, _) in PROCS.items():
        pid = read_pid(runs, name)
        if pid == -1: bad.append(f"{name}: its pid file is unreadable"); pids[name] = None; continue
        if not pid or not alive(pid): pids[name] = None; continue
        cl = cmdline(pid)
        if cl is None or script not in cl: bad.append(f"{name}: pid {pid} is alive but cannot be identified as {script}"); pids[name] = None; continue
        pids[name] = pid
    return bad, pids

def start(root, name):
    _, _, script, args = PROCS[name]
    cwd = Path(root) / "tools" / "runner"
    log = open(Path(os.environ.get("RUNNER_RUNS") or cwd / ".runs") / f"{name.replace(' ', '_')}.restart.log", "a")
    kw = {"creationflags": NO_WINDOW | NEW_GROUP} if IS_NT else {"start_new_session": True}   # Windows: detached, no console window, so closing the owner's window does not kill it (as slack_io.start)
    p = subprocess.Popen([sys.executable, str(cwd / script), *args], cwd=str(cwd), stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **kw)
    return p.pid

def stop(pid):
    if IS_NT: _run(["taskkill", "/F", "/T", "/PID", str(int(pid))])      # the whole process tree, as slack_io.stop
    else: os.kill(pid, signal.SIGTERM)
    for _ in range(50):
        if not alive(pid): return True
        time.sleep(0.2)
    return not alive(pid)

def main(check=False, root=None, runs=None, backup_dir=None, remote=None, starter=start, stopper=stop, clock=time.time):
    """-> 0 done / dry run, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    if root is None:
        rc, out = git(Path.cwd(), "rev-parse", "--show-toplevel")
        if rc: print("Not inside the repo checkout. Nothing changed."); return 1
        root = out
    root = Path(root); runs = Path(runs or os.environ.get("RUNNER_RUNS") or root / "tools" / "runner" / ".runs")
    bad, pids = survey(root, runs, remote)
    for name in PROCS: print(f"  {name}: " + (f"running, pid {pids[name]}" if pids.get(name) else "not running"))
    if bad:
        for b in bad: print("  NOT SAFE: " + b)
        print("Nothing changed."); return 1
    if check:
        for name, pid in pids.items(): print(f"CHECK: would {'stop pid ' + str(pid) + ' and ' if pid else ''}start {name} from {root} (back up its state file first).")
        print("CHECK: nothing changed."); return 0
    bak = Path(backup_dir) if backup_dir else Path.home() / ".oren" / "backups" / f"restart_all-{time.strftime('%Y%m%d-%H%M%S')}"
    bak.mkdir(parents=True, exist_ok=True)
    for f, *_ in PROCS.values():
        if (runs / f).is_file(): shutil.copy2(runs / f, bak / f)
    print(f"Backup: {bak}")
    runs.mkdir(parents=True, exist_ok=True)
    started = {}
    try:
        for name, pid in pids.items():
            if pid and not stopper(pid): raise RuntimeError(f"{name} (pid {pid}) did not stop")
            if name == "watchdog": (runs / PROCS[name][0]).unlink(missing_ok=True)   # its lock holds the old pid; the new loop takes the file itself
            started[name] = (starter(root, name), clock())
    except Exception as e:
        print(f"Stopped half-way ({type(e).__name__}: {e}). Undo/finish: start what is not running ({_py.cmd("tools/runner/<script>")}), state files saved in {bak}"); return 2
    mt = git(root, "log", "-1", "--format=%ct", "HEAD")[1]
    mts = int(mt) if mt.isdigit() else 0
    for name, (pid, at) in started.items():
        print(f"  {name}: started pid {pid} at {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(at))}; code is {'newer' if at > mts else 'NOT newer'} than the main commit "
              f"({time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(mts))})")
    print(f"Done. Undo: the old state files are in {bak}; to go back stop the three new pids and start the old code (git checkout the old commit first).")
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__, cwd_repo=True)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
