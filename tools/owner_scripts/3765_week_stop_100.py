#!/usr/bin/env python3
"""Owner script (#3765, owner order 12 Dec; #1486, #1673). Agents run it only through tools/runner/script_gate.py after an independent approver (kind pc-setting, #4119); else the owner runs it. Sets governor_week_stop (no new run from this weekly percent until the reset)
to 100 in the untracked tools/runner/config.local.toml. It replaces #2251 (99 + --restore): the owner does not run 2251 or its --restore.
Rules: backup of config.local.toml first (outside the repo, path printed); changes nothing if the file is unexpected (does not parse, or the key is not a plain top-level number);
all other keys stay; verifies the file reads back before it says Done; prints the undo (copy the backup back).
What still stops before 100 (printed by the script too): the runner's limit-hit stop at week 99 % is fixed in code (runner.week_gate), not a setting; it is lifted only
in the last week_end_free_h hours before the weekly reset (config.toml, now 3). So: new runs stop at 99 %, except in those last hours, where nothing stops below 100.
  --check    = dry run: changes NOTHING (no file, no backup) and prints what it would do.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Runs in the git repo of the CURRENT folder (also as a copy outside the repo: git show origin/main:tools/owner_scripts/3765_week_stop_100.py > ../3765.py)."""
import argparse, re, subprocess, sys, time, tomllib
from pathlib import Path

LOCAL, KEY, WANT = "tools/runner/config.local.toml", "governor_week_stop", 100
LINE = re.compile(rf"^{KEY}\s*=\s*\d+\s*(#.*)?$")

NOTE = ("Still stops before 100: the limit-hit stop at week 99 % is fixed in the runner code (not a setting); it is lifted only in the last week_end_free_h hours (config.toml, now 3) before the weekly reset.")

def checkout(cwd=None):
    p = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    return p.stdout.strip() if p.returncode == 0 else ""

def edit(text, value):
    """Pure: the file text with the top-level key set (replaced in place, else put before the first [table])."""
    lines, new = text.split("\n"), f"{KEY} = {value}"
    for i, l in enumerate(lines):
        if l.startswith("["): break
        if LINE.match(l.strip()): lines[i] = new; return "\n".join(lines)
    for i, l in enumerate(lines):
        if l.startswith("["): return "\n".join(lines[:i] + [new, ""] + lines[i:])
    return text.rstrip("\n") + ("\n" if text.strip() else "") + new + "\n"

def main(check=False, root=None, backup_dir=None, cwd=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = root or checkout(cwd)
    if not root: print("This folder is not inside the repo. Open the repo folder and run it there. Nothing changed."); return 1
    root = Path(root); loc = root / LOCAL; want = WANT
    print(f"Checkout: {root}")
    old_b = loc.read_bytes() if loc.is_file() else None
    try: old = tomllib.loads(old_b.decode("utf-8")) if old_b is not None else {}
    except (ValueError, UnicodeDecodeError) as e: print(f"{LOCAL} does not parse ({e}). Nothing changed."); return 1
    if KEY in old and (type(old[KEY]) is not int or not any(LINE.match(l.strip()) for l in old_b.decode("utf-8").split("\n"))):
        print(f"{KEY} in {LOCAL} is not a plain top-level number. Nothing changed."); return 1
    if old.get(KEY) == want: print(f"Already done: {KEY} = {want}. Nothing changed."); return 0
    print(f"  sets: {KEY} = {want}  (now: {old.get(KEY, 'not set, config.toml applies')})")
    if check: print(NOTE); print(f"CHECK: would back up {LOCAL} and set {KEY} = {want}; other keys stay. Nothing changed."); return 0
    bak = Path(backup_dir or Path.home() / "factory_backups" / f"3765-{time.strftime('%Y%m%d-%H%M%S')}")
    bak.mkdir(parents=True, exist_ok=True)
    if old_b is not None: (bak / "config.local.toml").write_bytes(old_b)
    print(f"Backup: {bak}" + ("" if old_b is not None else " (there was no config.local.toml)"))
    undo = f"copy {bak / 'config.local.toml'} over {loc}" if old_b is not None else f"delete {loc}"
    try:
        loc.write_text(edit(old_b.decode("utf-8") if old_b is not None else "", want), encoding="utf-8", newline="\n")
        got = tomllib.loads(loc.read_text(encoding="utf-8"))
        if got.get(KEY) != want or {k: v for k, v in got.items() if k != KEY} != {k: v for k, v in old.items() if k != KEY}: raise ValueError("the file does not read back as expected")
    except (OSError, ValueError) as e:
        try:
            if old_b is not None: loc.write_bytes(old_b)
            else: loc.unlink(missing_ok=True)
        except OSError: print(f"Stopped half-way ({e}). Undo: {undo}"); return 2
        print(f"Stopped ({e}); your file is restored. Nothing changed."); return 1
    print(f"Done. {KEY} = {want}. Undo: {undo}")
    print(NOTE); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check))
