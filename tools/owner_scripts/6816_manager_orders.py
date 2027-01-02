#!/usr/bin/env python3
"""Owner script (#6816): lets the factory accept the manager's instructions (order, stop, restart). It writes one line, `manager_orders_dir`, in the untracked
tools/runner/config.local.toml. The folder's name is private: it is read from ~/manager/orders-dir.txt, never from this repo, and shown on the screen.
Nothing is written unless the folder belongs to exactly the Linux user `manager` and nobody else can write to it.
  --check  = dry run: changes NOTHING and prints what it would do.
  --undo   = takes the line out again: every instruction is then only a request.
Backup first (outside the repo, path printed); reads the file back before it says Done. Any other flag stops with exit code 2 before any change."""
import argparse, os, pwd, stat, sys, time, tomllib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py

USER = "manager"      # the same name as in manager_orders.py; only root can make a user or change who it is
KEY, NOTE, ME = "manager_orders_dir", "manager/orders-dir.txt", "tools/owner_scripts/6816_manager_orders.py"

def why_not(d, uid=None, lstat=os.lstat):
    """'' when the folder is the manager's own, nobody else can write to it and we can read it, else the reason."""
    try: uid = pwd.getpwnam(USER).pw_uid if uid is None else uid
    except KeyError: return f"there is no user {USER} here"
    if uid in (0, os.getuid()): return "the manager has no user of its own here"
    if not os.path.isabs(d) or any(ord(c) < 32 for c in d): return "it is not a full path"
    try: s = lstat(d)
    except OSError as e: return f"it cannot be opened ({type(e).__name__})"
    if not stat.S_ISDIR(s.st_mode): return "it is not a folder, or it is a link"
    if s.st_uid != uid: return "it does not belong to the manager's own user"
    if s.st_mode & 0o022: return "others can write to it"
    return "" if os.access(d, os.R_OK | os.X_OK) else "the factory cannot read it"

def main(check=False, undo=False, root=None, home=None, backup_dir=None, test=why_not):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 3 stopped half-way (what to undo is printed)."""
    here, home = Path(root or _py.main_checkout()) / "tools" / "runner", Path(home or Path.home()); loc = here / "config.local.toml"
    if not (here / "manager_orders.py").is_file(): print("The check script manager_orders.py is not here yet. Nothing changed."); return 1
    sys.path.insert(0, str(here)); import localcfg
    try: old = localcfg._read(loc) if loc.exists() else {}
    except (OSError, ValueError) as e: print(f"{loc.name} cannot be read ({type(e).__name__}). Nothing changed."); return 1
    d = None
    if not undo:
        try: d = (home / NOTE).read_text(encoding="utf-8").strip()
        except (OSError, ValueError): print(f"The folder's name is not in ~/{NOTE}. Nothing changed."); return 1
        bad = test(d)
        if bad: print(f"The folder {d} is not taken: {bad}. Nothing changed."); return 1
    if old.get(KEY) == d: print("Already done. Nothing changed."); return 0
    say = f"{KEY} = {d}" if d else f"take out {KEY}"
    if check: print(f"CHECK: would back up {loc} and write: {say}. Nothing changed."); return 0
    bak = Path(backup_dir or Path(os.environ.get("OREN_HOME") or home / "factory_backups")) / f"6816-{time.strftime('%Y%m%d-%H%M%S')}"
    try:
        bak.mkdir(parents=True, exist_ok=True)
        if loc.exists(): (bak / loc.name).write_bytes(loc.read_bytes())
    except OSError as e: print(f"No backup could be made ({type(e).__name__}). Nothing changed."); return 1
    print(f"Backup: {bak}" + ("" if (bak / loc.name).exists() else " (there was no config.local.toml)"))
    want = {**old, KEY: d}
    if not d: want.pop(KEY)
    try:
        localcfg._write_key(loc, KEY, bool(d), d)
        if localcfg._read(loc) != want: raise ValueError("the file does not read back as written")
    except (OSError, ValueError) as e: print(f"Stopped ({e}). If {loc} changed, undo: copy {bak / loc.name} over it"); return 3
    print(f"Done: {say}. Undo: {_py.cmd(ME + ' --undo')}"); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    g.add_argument("--undo", action="store_true", help="take the line out again")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, undo=a.undo))
