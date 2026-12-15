#!/usr/bin/env python3
"""Owner script (#1732, #1486, #1673): turns the Playwright plugin off for the sessions started in this repo folder (the control sessions), by writing
`enabledPlugins: {"<playwright plugin>": false}` into .claude/settings.local.json (local, not committed). Playwright starts a node MCP process per session; with
4 control sessions that is RAM the PC load metric I4 sees. The game tests run in CI and cloud sessions, never on this PC (#284), so the control sessions do not need it.
Agents never run it. Backup first (outside the repo, path printed); changes nothing if the file is unreadable or has an unexpected shape; undo is printed.
  --check  = dry run: changes NOTHING (no file, no backup) and prints what it would write.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Run from the repo root: python3 tools/owner_scripts/1732_playwright_off.py [--check]
Done check: restart the control sessions, then `/plugin` shows playwright off; health I4 (PC load) goes under 90 %."""
import argparse, json, os, shutil, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print

SETTINGS = ".claude/settings.local.json"
DEFAULT_PLUGIN = "playwright@claude-plugins-official"

def user_playwright_plugins(home=None):
    """Names of playwright plugins listed in the owner's user-level settings (read only); the default name is always included."""
    names = {DEFAULT_PLUGIN}
    f = Path(home or Path.home()) / ".claude" / "settings.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8")); ep = d.get("enabledPlugins", {}) if isinstance(d, dict) else {}
        if isinstance(ep, dict): names |= {k for k in ep if isinstance(k, str) and k.lower().startswith("playwright")}
    except (OSError, ValueError): pass
    return sorted(names)

def main(check=False, root=None, backup_dir=None, home=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 3 stopped half-way (what to undo is printed; 2 is only for an unknown flag)."""
    root = Path(root or Path(__file__).resolve().parents[2]); f = root / SETTINGS
    cur_text = None; data = {}
    if f.exists():
        try: cur_text = f.read_text(encoding="utf-8"); data = json.loads(cur_text) if cur_text.strip() else {}
        except (OSError, ValueError): print(f"{f} cannot be read as JSON. Nothing changed."); return 1
        if not isinstance(data, dict) or not isinstance(data.get("enabledPlugins", {}), dict):
            print(f"{f} has an unexpected shape. Nothing changed."); return 1
    have = data.get("enabledPlugins", {})
    new = [p for p in user_playwright_plugins(home) if have.get(p) is not False]
    if not new: print("Already done. Nothing changed."); return 0
    if check:
        print(f"CHECK: would back up {SETTINGS} outside the repo and set to false in enabledPlugins:"); [print("  " + p) for p in new]; print("Nothing changed. Real run: " + _py.cmd("tools/owner_scripts/1732_playwright_off.py")); return 0
    bak = Path(backup_dir or Path(os.environ.get("OREN_HOME") or Path.home() / "factory_backups")) / f"settings.local.json.{time.strftime('%Y%m%d-%H%M%S')}"
    try:
        bak.parent.mkdir(parents=True, exist_ok=True)
        if f.exists(): shutil.copy2(f, bak); print(f"Backup: {bak}")
        else: bak.write_text("", encoding="utf-8"); print(f"No settings file before; empty marker: {bak}")
        ep = data.setdefault("enabledPlugins", {})
        for p in new: ep[p] = False
        f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError as e: print(f"Stopped half-way ({type(e).__name__}). Undo: restore {bak} over {f} (empty marker = delete {f})"); return 3
    print(f"Done. Playwright off for {len(new)} plugin name(s). Restart the control sessions, then check: " + _py.cmd("tools/owner_scripts/1732_playwright_off.py --check") + f" (says Already done). Undo: restore {bak} over {f}" + (" (empty marker = delete the file)" if cur_text is None else "")); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
