#!/usr/bin/env python3
"""Owner script (owner 9 Dec: 'yes for all' to routing reviews to the plan; #1486, #1673). Agents never run it. Switches the API-credit review lane OFF
([credit_review] enabled = false in the untracked tools/runner/config.local.toml), so reviews run on the plan again. The credit stays; --restore turns the lane back on.
Rules: backup of config.local.toml first (outside the repo, path printed); changes nothing if the file is unexpected (does not parse, no [credit_review] table, or its
enabled line is not a plain true/false); all other keys stay; verifies the file reads back before it says Done; prints the undo.
  --check    = dry run: changes NOTHING (no file, no backup) and prints what it would do.
  --restore  = the step back: [credit_review] enabled = true.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Runs in the git repo of the CURRENT folder."""
import argparse, re, subprocess, sys, time, tomllib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py

LOCAL, TABLE = "tools/runner/config.local.toml", "credit_review"
LINE = re.compile(r"^enabled\s*=\s*(true|false)\s*(#.*)?$")

def checkout(cwd=None):
    p = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    return p.stdout.strip() if p.returncode == 0 else ""

def edit(text, value):
    """Pure: the text with `enabled` inside [credit_review] set to value; None when the table or a plain enabled line is not there."""
    lines, inside, hit = text.split("\n"), False, None
    for i, l in enumerate(lines):
        s = l.strip()
        if s.startswith("["): inside = (s == f"[{TABLE}]"); continue
        if inside and LINE.match(s): hit = i; break
    if hit is None: return None
    lines[hit] = f"enabled = {'true' if value else 'false'}" + (chr(13) if lines[hit].endswith(chr(13)) else "")   # keep a Windows line ending
    return "\n".join(lines)

def main(check=False, restore=False, root=None, backup_dir=None, cwd=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = root or checkout(cwd)
    if not root: print("This folder is not inside the repo. Open the repo folder and run it there. Nothing changed."); return 1
    root = Path(root); loc = root / LOCAL; want = bool(restore)
    print(f"Checkout: {root}")
    if not loc.is_file(): print(f"{LOCAL} is not there. Nothing changed."); return 1
    old_b = loc.read_bytes()
    try: old = tomllib.loads(old_b.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e: print(f"{LOCAL} does not parse ({e}). Nothing changed."); return 1
    new_text = edit(old_b.decode("utf-8"), want)
    if new_text is None or type(old.get(TABLE, {}).get("enabled")) is not bool:
        print(f"[{TABLE}] enabled in {LOCAL} is not a plain true/false line. Nothing changed."); return 1
    if old[TABLE]["enabled"] == want: print(f"Already done: [{TABLE}] enabled = {str(want).lower()}. Nothing changed."); return 0
    print(f"  sets: [{TABLE}] enabled = {str(want).lower()}  (now: {str(old[TABLE]['enabled']).lower()})")
    if check: print(f"CHECK: would back up {LOCAL} and set [{TABLE}] enabled = {str(want).lower()}; other keys stay. Nothing changed."); return 0
    bak = Path(backup_dir or Path.home() / "factory_backups" / f"reviews-to-plan-{time.strftime('%Y%m%d-%H%M%S')}")
    bak.mkdir(parents=True, exist_ok=True); (bak / "config.local.toml").write_bytes(old_b)
    print(f"Backup: {bak}")
    undo = f"copy {bak / 'config.local.toml'} over {loc}"
    try:
        loc.write_text(new_text, encoding="utf-8", newline="\n")
        got = tomllib.loads(loc.read_text(encoding="utf-8"))
        exp = {**old, TABLE: {**old[TABLE], "enabled": want}}
        if got != exp: raise ValueError("the file does not read back as expected")
    except (OSError, ValueError) as e:
        try: loc.write_bytes(old_b)
        except OSError: print(f"Stopped half-way ({e}). Undo: {undo}"); return 2
        print(f"Stopped ({e}); your file is restored. Nothing changed."); return 1
    print(f"Done. Reviews now run on the {'API credit' if want else 'plan'}. Undo: {undo}; or run this script with --restore: "
          + _py.cmd("tools/owner_scripts/reviews_to_plan.py --restore"))
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--restore", action="store_true", help="turn the API-credit review lane back on")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, restore=a.restore))
