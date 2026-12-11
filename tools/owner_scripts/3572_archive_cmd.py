#!/usr/bin/env python3
"""Owner script (#3572, #1486, #1673). Agents never run it. Tells the factory HOW to archive an old control session after a handover:
writes `archive_cmd` (an argv template, `{session}` = the session id) into the untracked tools/runner/config.local.toml.
No archive way could be found from a script on this PC (the claude CLI `rm` only handles background sessions), so you give the way:
  python3 tools/owner_scripts/3572_archive_cmd.py --cmd "<program> <args> {session}" [--check]
Rules: backup first (outside the repo, path printed); changes nothing if something is unexpected (no {session} in the command, an
archive_cmd already set); prints the undo.
  --check  = dry run: changes NOTHING (no file, no backup) and prints what it would write.
  --undo   = removes the archive_cmd line again (restores the backup).
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Run from the repo root."""
import argparse, os, re, shlex, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431

LOCAL = "tools/runner/config.local.toml"
LINE = re.compile(r"^archive_cmd\s*=.*$", re.M)

def main(check=False, cmd="", undo=False, root=None, backup_dir=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = Path(root or Path(__file__).resolve().parents[2]); loc = root / LOCAL
    old = loc.read_text(encoding="utf-8") if loc.exists() else ""
    if undo:
        if not LINE.search(old): print("No archive_cmd in config.local.toml. Nothing changed."); return 0
        if check: print("CHECK: would back up config.local.toml and remove the archive_cmd line. Nothing changed."); return 0
        bak = _backup(old, backup_dir); loc.write_text(LINE.sub("", old).strip("\n") + "\n", encoding="utf-8", newline="\n")
        print(f"Backup: {bak}\nDone. archive_cmd removed."); return 0
    parts = shlex.split(cmd or "")
    if not parts or not any("{session}" in x for x in parts):
        print('Give the archive command with --cmd "<program> <args> {session}" ({session} = the session id). Nothing changed.'); return 1
    if LINE.search(old): print("config.local.toml already has an archive_cmd; remove it with --undo first. Nothing changed."); return 1
    line = "archive_cmd = " + '"' + cmd.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if check: print(f"CHECK: would back up config.local.toml and add: {line}. Nothing changed."); return 0
    bak = _backup(old, backup_dir)
    try: loc.write_text((old.rstrip("\n") + "\n" if old.strip() else "") + line + "\n", encoding="utf-8", newline="\n")
    except OSError as e: print(f"Write failed ({e}). Undo: copy {bak} over {loc}"); return 2
    print(f"Backup: {bak}\nDone. Undo: " + _py.cmd("tools/owner_scripts/3572_archive_cmd.py --undo")); return 0

def _backup(text, backup_dir=None):
    d = Path(backup_dir or Path(os.environ.get("OREN_HOME") or Path.home() / ".oren") / "backups" / f"3572-{time.strftime('%Y%m%d-%H%M%S')}")
    d.mkdir(parents=True, exist_ok=True); (d / "config.local.toml").write_text(text, encoding="utf-8"); return d / "config.local.toml"

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--undo", action="store_true", help="remove the archive_cmd line again")
    ap.add_argument("--cmd", default="", help='the archive command, e.g. "<program> <args> {session}"')
    return ap.parse_args(argv)

if __name__ == "__main__":
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, cmd=a.cmd, undo=a.undo))
