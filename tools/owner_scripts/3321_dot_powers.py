#!/usr/bin/env python3
"""Owner script (#3321, #3716, #1486, #1673): turns the Dot DO switch ON. Agents never run it.
The switch is one small file in the private folder: <private folder>/dot/relay_owner_order = {"on": true, "daily_cap": 3} (the folder is OREN_HOME, else ~/.oren/).
While it is on, a verified Dot request `DO <task> "<your own words>"` starts an owner worker (tools/runner/dot_do.py). It never lets the Dot approve, merge, change settings,
touch money or secrets (hard-stop list), it needs your own quoted message, at most daily_cap workers a day, and every worker's PR still needs the normal review and merge rules.
Rules: backup of the file first (outside the repo, in the private folder, path printed); changes nothing if the file is unexpected (does not parse, not exactly on + daily_cap);
verifies the switch reads back before it says Done; prints no secret (only on/off and the cap); prints the undo.
  no flag  = turn it ON (the daily cap you already set stays, else 3).
  --undo   = turn it OFF (the file stays with on = false).
  --check  = dry run: changes NOTHING (no file, no folder, no backup) and prints what it would do.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Run from the repo root: python3 tools/owner_scripts/3321_dot_powers.py [--check | --undo]"""
import argparse, json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print

ME = "tools/owner_scripts/3321_dot_powers.py"
DEFAULT_CAP = 3

def home(): return Path(os.environ.get("OREN_HOME") or "~/.oren/").expanduser()

def read(p):
    """-> (on, cap, raw text or None) of the switch file; raises ValueError when it is not exactly {"on": bool, "daily_cap": int >= 0} (daily_cap may be missing)."""
    if not p.exists(): return False, DEFAULT_CAP, None
    raw = p.read_text(encoding="utf-8")
    d = json.loads(raw)
    cap = d.get("daily_cap", DEFAULT_CAP) if isinstance(d, dict) else None
    if not isinstance(d, dict) or set(d) - {"on", "daily_cap"} or not isinstance(d.get("on"), bool) or type(cap) is not int or cap < 0:
        raise ValueError('not {"on": true|false, "daily_cap": N}')
    return d["on"], cap, raw

def write(p, d):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp"); tmp.write_text(json.dumps(d), encoding="utf-8", newline="\n"); os.replace(tmp, p)

def main(check=False, undo=False, home=None, backup_dir=None, out=print):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    h = Path(home) if home else globals()["home"](); p = h / "dot" / "relay_owner_order"
    want = not undo
    try: on, cap, raw = read(p)
    except (OSError, ValueError) as e:     # a folder in its place, unreadable, not json, wrong shape: touch nothing
        out(f"{p} is not what this script expects ({e}). Nothing changed."); return 1
    out(f"Dot DO switch: {'ON' if on else 'OFF'} (daily cap {cap}); wanted: {'ON' if want else 'OFF'}")
    if on == want and (raw is not None or undo):
        out(f"Already {'on' if want else 'off'}. Nothing changed."); return 0
    if check:
        out(f"CHECK: would back up the switch file, then set it {'ON' if want else 'OFF'} (daily cap {cap}). Nothing changed."); return 0
    bak = Path(backup_dir) if backup_dir else h / "backups" / "3321_dot_powers" / time.strftime("%Y%m%d-%H%M%S")
    bak.mkdir(parents=True, exist_ok=True)
    if raw is not None: (bak / "relay_owner_order").write_text(raw, encoding="utf-8", newline="\n")
    out(f"Backup: {bak}" + ("" if raw is not None else " (there was no switch file)"))
    undo_line = f"Undo: {_py.cmd(ME + ('' if undo else ' --undo'))}"
    try:
        write(p, {"on": want, "daily_cap": cap})
        if read(p)[:2] != (want, cap): raise ValueError("the switch does not read back as asked")
    except (OSError, ValueError) as e:
        try:
            if raw is not None: p.write_text(raw, encoding="utf-8", newline="\n")
            else: p.unlink(missing_ok=True)
        except OSError: out(f"Stopped half-way ({e}). To restore: copy {bak / 'relay_owner_order'} over {p}" if raw is not None else f"Stopped half-way ({e}). To restore: delete {p}"); return 2
        out(f"Stopped ({e}); the old switch is restored. Nothing changed."); return 1
    out(f"Done: the Dot DO switch is {'ON' if want else 'OFF'} (daily cap {cap}). {undo_line}")
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--undo", action="store_true", help="turn the switch OFF again; without it the script turns it ON")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, undo=a.undo))
