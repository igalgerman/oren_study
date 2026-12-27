#!/usr/bin/env python3
"""#5665: update the installed factory-board panel on the PC to this checkout's view (the SERVER section). Owner-only: it changes herdr-app's folder.
While the factory runs on the server nothing on the PC refreshes the installed copy, so this does it once (board.view_sync).
Run on the PC, after `git pull --ff-only`: python tools/owner_scripts/5665_pc_board.py [--check | --undo]
Backup first (~/factory_backups/5665, path printed); nothing changes when the installed panel is missing or reads another folder. herdr-app reloads by itself."""
import argparse, os, shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py
ROOT = Path(__file__).resolve().parents[2]

def app_home():
    return Path(os.environ.get("HERDR_APP_HOME") or Path(os.environ.get("USERPROFILE") or Path.home()) / ".config" / "herdr-app")

def _sync(runs, home):
    sys.path.insert(0, str(ROOT / "tools" / "herdr" / "factory-board")); import board
    return board.view_sync(runs, home)

def main(check=False, undo=False, home=None, runs=None, backup=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed)."""
    home, runs = Path(home or app_home()), Path(runs or ROOT / "tools" / "runner" / ".runs")
    mod, backup = home / "mods" / "factory-board", Path(backup or Path.home() / "factory_backups" / "5665")
    if undo:
        if not backup.is_dir(): print(f"No backup in {backup}. Nothing changed."); return 1
        if check: print(f"CHECK: would copy {backup} back to {mod}. Nothing changed."); return 0
        shutil.copytree(backup, mod, dirs_exist_ok=True); print(f"Restored the panel from {backup}."); return 0
    if not (mod / "main.js").is_file(): print(f"No installed panel in {mod}. Nothing changed."); return 1
    with tempfile.TemporaryDirectory() as tmp:      # a dry run on a copy says which files differ
        shutil.copytree(mod, Path(tmp) / "mods" / "factory-board")
        todo = _sync(runs, tmp)
    if not todo:
        same = "fold-server" in (mod / "main.js").read_text(encoding="utf-8")
        print("Already done: the panel has the server section. Nothing changed." if same else f"The installed panel reads another folder than {runs}. Nothing changed."); return 0 if same else 1
    if check: print(f"CHECK: would back up {mod} to {backup} and update {', '.join(todo)}. Nothing changed."); return 0
    shutil.copytree(mod, backup, dirs_exist_ok=True); print(f"Backup: {backup}")
    done = _sync(runs, home)
    if sorted(done) != sorted(todo): print(f"Stopped: only {done} of {todo} were written."); print("Undo: " + _py.cmd("tools/owner_scripts/5665_pc_board.py --undo")); return 1
    print(f"Done: updated {', '.join(done)}. Undo: " + _py.cmd("tools/owner_scripts/5665_pc_board.py --undo"))
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--undo", action="store_true", help="put the backed up panel back")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:])
    sys.exit(main(check=a.check, undo=a.undo))
