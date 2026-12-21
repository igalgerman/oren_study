#!/usr/bin/env python3
"""Owner script: re-install our own logon recover scheduled task (see TASK; tools/runner/recover.py) so it runs recover.py with pythonw (no cmd.exe, no console window) (#1890, #1486, #1673).
Agents run it only through tools/runner/script_gate.py after an independent approver (kind pc-setting, #4119); else the owner runs it.
Rules: backup first (the task XML, outside the repo, path printed); change nothing if something is unexpected; the undo is printed.
  Windows only. Re-creating a task may need an administrator terminal: if it fails the script says so and the old task is untouched.
  Already on pythonw = nothing to do (no backup).
  --check  = dry run: changes NOTHING (no task, file or backup) and prints what it would do.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Run from the repo root: python3 tools/owner_scripts/1890_recover_task.py [--check]"""
import argparse, os, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNNER = HERE.parent / "runner"
TASK = "Oren recover"
IS_NT = os.name == "nt"          # the owner's PC is Windows; the tests flip this

def _run(cmd, timeout=60):
    """-> (rc, stdout); never raises. The tests swap it."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, stdin=subprocess.DEVNULL, creationflags=0x08000000 if IS_NT else 0)
        return p.returncode, p.stdout
    except (OSError, subprocess.SubprocessError): return 1, ""

def uses_pythonw(xml):
    """The task XML runs pythonw on recover.py directly (no recover.cmd, no cmd.exe)."""
    low = xml.lower()
    return "pythonw.exe" in low and "recover.py" in low and "recover.cmd" not in low and "cmd.exe" not in low

def main(check=False, run=None, backup_dir=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    run = run or _run
    if not IS_NT: print("This is for the Windows PC. Nothing changed."); return 1
    rc, xml = run(["schtasks", "/Query", "/TN", TASK, "/XML"])
    if rc != 0 or not xml.strip(): print(f"Cannot read the task '{TASK}' (does it exist? Install it with: python tools\\runner\\recover.py --install). Nothing changed."); return 1
    if uses_pythonw(xml): print(f"'{TASK}' already runs pythonw directly. Nothing to do."); return 0
    sys.path.insert(0, str(RUNNER))
    import beatcheck, recover
    pyw = beatcheck.pythonw()
    if not pyw.lower().endswith("pythonw.exe"): print(f"pythonw.exe not found next to {sys.executable}. Nothing changed."); return 1
    user = (os.environ.get("USERDOMAIN", "") + "\\" if os.environ.get("USERDOMAIN") else "") + os.environ.get("USERNAME", "")
    cmd = recover.install_cmd(pyw, str(RUNNER / "recover.py"), user)
    if check:
        print(f"CHECK: would save the task XML of '{TASK}' to a backup, then run: {' '.join(cmd)}\nNeeds an administrator terminal if the task was made as admin. Nothing changed."); return 0
    bk = Path(backup_dir or Path(tempfile.gettempdir()) / f"oren_recover_task_backup_{time.strftime('%Y%m%d_%H%M%S')}"); bk.mkdir(parents=True, exist_ok=True)
    (bk / "task.xml").write_text(xml, encoding="utf-8"); print(f"Backup: {bk / 'task.xml'}")
    undo = f'schtasks /Create /F /TN "{TASK}" /XML "{bk / "task.xml"}"'
    rc, out = run(cmd)
    if rc != 0: print(f"Install failed (try again in an administrator terminal): {out.strip()[:200]}\nThe old task is unchanged. Undo (if needed): {undo}"); return 2
    rc, xml2 = run(["schtasks", "/Query", "/TN", TASK, "/XML"])
    if rc != 0 or not uses_pythonw(xml2): print(f"The task did not change as expected. Undo: {undo}"); return 2
    print(f"Done: '{TASK}' runs pythonw recover.py (no window). Undo: {undo}")
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
