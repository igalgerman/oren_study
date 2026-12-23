#!/usr/bin/env python3
"""Owner script (#3361, part of #3317, #1486, #1673): turns the Playwright and mattpocock plugins off for the INSPECTOR session, by writing
`enabledPlugins: {"<plugin>": false}` into `.claude/settings.local.json` of the inspector folder (the parent of the repo checkout; local, not committed).
Owner-only: it edits a settings file. Agents never run it (only --check). Backup first (outside the repo, path printed); changes nothing if the file is
unreadable or has an unexpected shape; the undo is printed. Other settings are untouched.
  --check  = dry run: changes NOTHING (no file, no backup) and prints what it would write.
  --undo   = puts the newest backup of this script back (an empty marker = the file did not exist = delete it).
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Done check: after the inspector's next refresh `/plugin` in the inspector shows both plugins off."""
import argparse, json, os, shutil, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print

SETTINGS = ".claude/settings.local.json"
PLUGINS = ("playwright@claude-plugins-official", "mattpocock-skills@claude-plugins-official")
PREFIX = "inspector-settings.local.json."
ME = "tools/owner_scripts/3317_inspector_slim.py"

def main(check=False, undo=False, folder=None, backup_dir=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 3 stopped half-way (what to undo is printed; 2 is only for an unknown flag)."""
    folder = Path(folder or Path(__file__).resolve().parents[3]); f = folder / SETTINGS   # inspector cwd = parent of the repo (recover.py)
    bdir = Path(backup_dir or Path(os.environ.get("OREN_HOME") or Path.home() / "factory_backups"))
    if undo:
        baks = sorted(bdir.glob(PREFIX + "*")) if bdir.is_dir() else []
        if not baks: print(f"No backup of this script in {bdir}. Nothing changed."); return 1
        b = baks[-1]
        if check: print(f"CHECK: would restore {b} over {f}. Nothing changed."); return 0
        try:
            if b.stat().st_size == 0: f.unlink(missing_ok=True)
            else: shutil.copy2(b, f)
        except OSError as e: print(f"Stopped ({type(e).__name__}). Nothing else changed."); return 3
        print(f"Restored {b}."); return 0
    cur_text = None; data = {}
    if f.exists():
        try: cur_text = f.read_text(encoding="utf-8"); data = json.loads(cur_text) if cur_text.strip() else {}
        except (OSError, ValueError): print(f"{f} cannot be read as JSON. Nothing changed."); return 1
        if not isinstance(data, dict) or not isinstance(data.get("enabledPlugins", {}), dict):
            print(f"{f} has an unexpected shape. Nothing changed."); return 1
    have = data.get("enabledPlugins", {})
    new = [p for p in PLUGINS if have.get(p) is not False]
    if not new: print("Already done. Nothing changed."); return 0
    if check:
        print(f"CHECK: would back up {f} outside the repo and set to false in enabledPlugins:"); [print("  " + p) for p in new]
        print("Nothing changed. Real run: " + _py.cmd(ME)); return 0
    bak = bdir / f"{PREFIX}{time.strftime('%Y%m%d-%H%M%S')}"
    try:
        bak.parent.mkdir(parents=True, exist_ok=True)
        if f.exists(): shutil.copy2(f, bak); print(f"Backup: {bak}")
        else: bak.write_text("", encoding="utf-8"); print(f"No settings file before; empty marker: {bak}")
        ep = data.setdefault("enabledPlugins", {})
        for p in new: ep[p] = False
        f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError as e: print(f"Stopped half-way ({type(e).__name__}). Undo: restore {bak} over {f} (empty marker = delete {f})"); return 3
    print(f"Done. {len(new)} plugin(s) off for the inspector. After its next refresh `/plugin` shows both off. Undo: " + _py.cmd(ME + " --undo")); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    g.add_argument("--undo", action="store_true", help="restore the newest backup of this script")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, undo=a.undo))
