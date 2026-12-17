#!/usr/bin/env python3
"""Owner script (#2067, #1486, #1673). Agents never run it. Moves the ONE local edit `game_checkout = "..."` out of the tracked
tools/runner/config.toml into the EXISTING untracked tools/runner/config.local.toml (appends the line, never overwrites the file), and
restores config.toml from git. (1837_config_local.py refuses this case because config.local.toml already exists.)
Rules: backup of both files first (outside the repo, path printed); changes nothing if config.toml differs from the committed one in anything
else than that one key, or config.local.toml already sets game_checkout to another value; verifies the merged result before it says Done; prints the undo.
  --check  = dry run: changes NOTHING (no file, no backup).
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Runs in the git repo of the CURRENT folder (also as a copy outside the repo: git show origin/main:tools/owner_scripts/2067_game_checkout_key.py > ../2067.py)."""
import argparse, json, os, subprocess, sys, time, tomllib
from pathlib import Path

CFG, LOCAL, KEY = "tools/runner/config.toml", "tools/runner/config.local.toml", "game_checkout"

def checkout(cwd=None):
    p = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    return p.stdout.strip() if p.returncode == 0 else ""

def main(check=False, root=None, backup_dir=None, cwd=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = root or checkout(cwd)
    if not root: print("This folder is not inside the repo. Open the repo folder and run it there. Nothing changed."); return 1
    root = Path(root); print(f"Checkout: {root}")
    cfg, loc = root / CFG, root / LOCAL
    if not cfg.is_file(): print(f"{CFG} not found here. Nothing changed."); return 1
    p = subprocess.run(["git", "-C", str(root), "show", f"HEAD:{CFG}"], capture_output=True)
    if p.returncode: print("Cannot read the committed config.toml. Nothing changed."); return 1
    head_b, work_b = p.stdout, cfg.read_bytes()
    try:
        head, work = tomllib.loads(head_b.decode("utf-8")), tomllib.loads(work_b.decode("utf-8"))
        local_b = loc.read_bytes() if loc.is_file() else b""
        local = tomllib.loads(local_b.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e: print(f"A config file does not parse ({e}). Nothing changed."); return 1
    if head_b == work_b: print("Already done. config.toml has no local edits. Nothing changed."); return 0
    if KEY in head or KEY not in work or not isinstance(work[KEY], str): print(f"config.toml is edited in another way than adding {KEY}. Nothing changed."); return 1
    rest = {k: v for k, v in work.items() if k != KEY}
    if rest != head: print(f"config.toml has other edits besides {KEY}. Nothing changed."); return 1
    if KEY in local and local[KEY] != work[KEY]: print(f"{LOCAL} already sets {KEY} to another value. Nothing changed."); return 1
    line = f"{KEY} = {json.dumps(work[KEY])}"
    append = KEY not in local
    print(f"  moves: {line}" + ("" if append else f"  (already in {LOCAL}; only config.toml is restored)"))
    if check: print(f"CHECK: would back up both files, {'append it to' if append else 'keep'} {LOCAL} and restore config.toml to the committed version. Nothing changed."); return 0
    bak = Path(backup_dir or Path(os.environ.get("OREN_HOME") or Path.home() / ".oren") / "backups" / f"2067-{time.strftime('%Y%m%d-%H%M%S')}")
    bak.mkdir(parents=True, exist_ok=True); (bak / "config.toml").write_bytes(work_b)
    if loc.is_file(): (bak / "config.local.toml").write_bytes(local_b)
    print(f"Backup: {bak}")
    undo = f"copy {bak / 'config.toml'} over {cfg}" + (f" and {bak / 'config.local.toml'} over {loc}" if loc.is_file() else f" and delete {loc}")
    try:
        if append:
            text = local_b.decode("utf-8")
            head_part, sep, tabs = text.partition("\n[")   # a top-level key must come before the first [table]
            new = (head_part.rstrip("\n") + "\n" if head_part.strip() else "") + line + "\n" + (("\n[" + tabs) if sep else "")
            loc.write_text(new, encoding="utf-8", newline="\n")
        cfg.write_bytes(head_b)
        got = tomllib.loads(loc.read_text(encoding="utf-8"))
        if got.get(KEY) != work[KEY] or any(got.get(k) != v for k, v in local.items()):
            raise ValueError("the local file does not read back as expected")
    except (OSError, ValueError) as e:
        try:
            cfg.write_bytes(work_b)
            if loc.is_file() or local_b: loc.write_bytes(local_b)
            else: loc.unlink(missing_ok=True)
        except OSError: print(f"Stopped half-way ({e}). Undo: {undo}"); return 2
        print(f"Stopped ({e}); your files are restored. Nothing changed."); return 1
    print(f"Done. config.toml is clean; {KEY} is in {LOCAL}. Undo: {undo}")
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__, cwd_repo=True)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
