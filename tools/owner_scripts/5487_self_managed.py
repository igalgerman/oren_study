#!/usr/bin/env python3
"""Owner script (#5487, #1486, #1673): turns the owner's "self-managed" rules of 23 Dec ON, once. After it: a reviewed wording change to an instruction file runs on an Opus
approval without your yes; reversible things the agents decide and only report (no 'judgment' or 'merge-system' question cards; a file delete that git can restore goes to the
Opus approver); cards and to-do news wait for ONE round a day (09:00 Israel). Money, logins and keys, privacy, irreversible deletes and settings or permissions stay yours.
It writes two small files in your private data folder (tools/runner/owner_auto.py); it changes no file of the repo.
Rules: backup first (outside the repo; the path is printed); nothing changes if something is unexpected; already on = untouched.
  --check  = dry run: changes NOTHING and prints what it would do.
  --undo   = back to what was there before the last real run.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Run from any folder: python3 <repo>/tools/owner_scripts/5487_self_managed.py [--check] [--undo]"""
import argparse, shutil, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print

NAMES = ("approved.json", "self_managed.json")
SELF = "tools/owner_scripts/5487_self_managed.py"
PREFIX = "5487_self_managed."

def backup_dir():
    """Outside the repo: a folder in the user's home."""
    return Path.home() / "owner_script_backups"

def _owner_auto():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
    try: import owner_auto; return owner_auto
    except ImportError: return None

def main(check=False, undo=False, home=None, backups=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    OA = _owner_auto()
    if OA is None: print("tools/runner/owner_auto.py not found in this checkout. Nothing changed."); return 1
    bdir = Path(backups or backup_dir())
    try: home = Path(home or __import__("playlog").HOME)
    except ImportError as e: print(f"Cannot reach your private data folder ({type(e).__name__}). Nothing changed."); return 1
    state = home / "owner_auto"
    if undo: return _undo(state, bdir, check)
    if OA.self_managed(home): print("Already done: the self-managed rules are on. Nothing changed."); return 0
    if check: print(f"CHECK: would back up {' and '.join(NAMES)} of {state} outside the repo, then turn the self-managed rules on. Nothing changed."); return 0
    bak = bdir / (PREFIX + time.strftime("%Y%m%d-%H%M%S"))
    try:
        bak.mkdir(parents=True, exist_ok=False)
        for n in NAMES:
            if (state / n).exists(): shutil.copy2(state / n, bak / n)
    except OSError as e: print(f"The backup failed ({e}). Nothing changed."); return 1
    print(f"Backup: {bak}")
    try: OA.turn_on(home)
    except OSError as e: print(f"Writing failed: {e}. Undo: " + _py.cmd(SELF + " --undo")); return 2
    print("Done: the self-managed rules are on.\nUndo: " + _py.cmd(SELF + " --undo"))
    return 0

def _undo(state, bdir, check):
    baks = sorted(bdir.glob(PREFIX + "*")) if bdir.exists() else []
    if not baks: print("No backup of this script found: it did not run here. Nothing changed."); return 1
    bak = baks[-1]
    if check: print(f"CHECK: would restore {state} from {bak}. Nothing changed."); return 0
    try:
        for n in NAMES:
            if (bak / n).exists(): shutil.copy2(bak / n, state / n)
            else: (state / n).unlink(missing_ok=True)
    except OSError as e: print(f"Restore failed: {e}. Copy the files of {bak} to {state} by hand."); return 2
    print(f"Restored from {bak}. The self-managed rules are as they were before."); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing")
    ap.add_argument("--undo", action="store_true", help="back to what was there before")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file; #4113: a held script refuses
    except ModuleNotFoundError: pass
    a = parse(sys.argv[1:])
    sys.exit(main(check=a.check, undo=a.undo))
