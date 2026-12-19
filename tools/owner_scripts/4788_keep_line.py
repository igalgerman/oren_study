#!/usr/bin/env python3
"""Owner script (#4802, part of #4788, #1486, #1673): applies the owner's 19 Dec decision to the 'Owner load' KEEP line of CLAUDE.md:
merge-system PRs no longer need his merge-OK card, the Opus approver decides. It removes ", and the merge OK of a merge-system PR after its Opus review (#3295)",
ends the list with "and clicks only his account can make" and adds "(merge-system PRs: the Opus approver decides, owner 19 Dec, #4788)". Nothing else changes.
Owner-only (CLAUDE.md is a hard stop). The agents never run it.
Rules: backup of CLAUDE.md first (outside the repo; the path is printed); nothing changes unless the old text is found exactly once; already done = untouched.
  --check  = dry run: changes NOTHING (no file, no backup) and prints the diff it would make.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Undo: copy the backup back over CLAUDE.md (the exact command is printed).
Run from any folder: python3 <repo>/tools/owner_scripts/4788_keep_line.py [--check]"""
import argparse, difflib, os, shutil, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print

OLD = "irreversible deletes, clicks only his account can make, and the merge OK of a merge-system PR after its Opus review (#3295). Everything"
NEW = "irreversible deletes, and clicks only his account can make (merge-system PRs: the Opus approver decides, owner 19 Dec, #4788). Everything"

def backup_dir():
    """Outside the repo: $OREN_HOME/backups, else ~/.oren/backups."""
    return Path(os.environ.get("OREN_HOME") or Path.home() / ".oren") / "backups"

def main(check=False, root=None, backups=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = Path(root or Path(__file__).resolve().parents[2])   # #4100: the repo root this file sits in, never a hard-coded path
    f = root / "CLAUDE.md"
    if not f.exists(): print(f"CLAUDE.md not found in {root}. Nothing changed."); return 1
    text = f.read_bytes().decode("utf-8")
    if NEW in text and OLD not in text: print("Already done. Nothing changed."); return 0
    if text.count(OLD) != 1: print(f"The expected KEEP text is in CLAUDE.md {text.count(OLD)} times (need exactly 1). Nothing changed."); return 1
    new = text.replace(OLD, NEW)
    diff = "".join(difflib.unified_diff(text.splitlines(True), new.splitlines(True), "CLAUDE.md (now)", "CLAUDE.md (after)", n=0))
    if check: print(diff + "CHECK: would back up CLAUDE.md outside the repo and make this one change. Nothing changed."); return 0
    bdir = Path(backups or backup_dir()); bdir.mkdir(parents=True, exist_ok=True)
    bak = bdir / f"CLAUDE.md.4788.{time.strftime('%Y%m%d-%H%M%S')}"
    shutil.copy2(f, bak); print(f"Backup: {bak}")
    try: f.write_bytes(new.encode("utf-8"))
    except OSError as e:
        print(f"Writing CLAUDE.md failed: {e}. Restore: copy {bak} over {f}"); return 2
    print(diff + f"Done: the KEEP line of 'Owner load' is changed in {f}.\nUndo: copy {bak} over {f}")
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print the diff")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file; #4113: a held script refuses
    except ModuleNotFoundError: pass
    sys.exit(main(check=parse(sys.argv[1:]).check))
