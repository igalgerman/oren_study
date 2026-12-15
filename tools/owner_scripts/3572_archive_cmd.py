#!/usr/bin/env python3
"""Owner script (#3572, #1486, #1673). Agents never run it. Tells the factory HOW to archive the old control session after a handover:
sets `archive_cmd` (an argv list; "{session}" = the old local session id, "{title}" = its Remote Control title) in the untracked tools/runner/config.local.toml.
Why a script: no scripted way to archive a session was found on the PC (Claude Code has no archive command; the claude.ai session list
archives only from its own Archive button). Run it once such a command exists; until then the factory writes a warn line per handover and archives nothing.
  python tools/owner_scripts/3572_archive_cmd.py [--check] -- <program> <args...> {title}
Rules: backup of config.local.toml first (outside the repo, path printed); changes nothing if something is unexpected (the file does not parse,
no {session}/{title} in the command, another archive_cmd already set); all other keys stay; checks the file reads back; prints the undo.
  --check  = dry run: changes NOTHING (no file, no backup) and prints what it would write.
  --undo   = removes archive_cmd again (backup first).
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Runs in the git repo of the CURRENT folder."""
import argparse, json, os, re, subprocess, sys, time, tomllib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431

LOCAL, KEY = "tools/runner/config.local.toml", "archive_cmd"
LINE = re.compile(rf"^{KEY}\s*=")

def checkout(cwd=None):
    p = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    return p.stdout.strip() if p.returncode == 0 else ""

def edit(text, value):
    """Pure: the file text with the top-level key set (before the first [table]) or, value None, with its line removed."""
    lines = [l for l in text.split("\n") if not LINE.match(l)]
    if value is None: return "\n".join(lines)
    new = f"{KEY} = " + json.dumps(value, ensure_ascii=False)      # a JSON list of strings is a valid TOML array
    for i, l in enumerate(lines):
        if l.startswith("["): return "\n".join(lines[:i] + [new, ""] + lines[i:])
    return "\n".join(lines).rstrip("\n") + ("\n" if "".join(lines).strip() else "") + new + "\n"

def main(check=False, cmd=(), undo=False, root=None, backup_dir=None, cwd=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = root or checkout(cwd)
    if not root: print("This folder is not inside the repo. Open the repo folder and run it there. Nothing changed."); return 1
    loc = Path(root) / LOCAL; cmd = [str(x) for x in cmd or []]
    old_b = loc.read_bytes() if loc.is_file() else None
    old_t = old_b.decode("utf-8", "replace") if old_b is not None else ""
    try: old = tomllib.loads(old_t)
    except ValueError as e: print(f"{LOCAL} does not parse ({e}). Nothing changed."); return 1
    if KEY in old and not any(LINE.match(l) for l in old_t.split("\n")): print(f"{KEY} in {LOCAL} is not a plain top-level line. Nothing changed."); return 1
    if undo:
        if KEY not in old: print(f"No {KEY} in {LOCAL}. Nothing to undo."); return 0
        want = None
    else:
        if not cmd or not any("{session}" in x or "{title}" in x for x in cmd):
            print('Give the archive command after --, with {session} or {title} where the session goes, e.g. -- <program> <args> {title}. Nothing changed.'); return 1
        if old.get(KEY) == cmd: print(f"Already done: {KEY} = {cmd}. Nothing changed."); return 0
        if old.get(KEY): print(f"{LOCAL} already sets {KEY} = {old[KEY]}; run with --undo first. Nothing changed."); return 1
        want = cmd
    say = f"remove {KEY}" if want is None else f"set {KEY} = {json.dumps(want, ensure_ascii=False)}"
    if check: print(f"CHECK: would back up {LOCAL} and {say}; other keys stay. Nothing changed."); return 0
    bak = Path(backup_dir or Path(os.environ.get("OREN_HOME") or Path.home() / "factory_backups") / f"3572-{time.strftime('%Y%m%d-%H%M%S')}")
    bak.mkdir(parents=True, exist_ok=True)
    if old_b is not None: (bak / "config.local.toml").write_bytes(old_b)
    print(f"Backup: {bak}" + ("" if old_b is not None else " (there was no config.local.toml)"))
    undo_line = f"copy {bak / 'config.local.toml'} over {loc}" if old_b is not None else f"delete {loc}"
    try:
        loc.parent.mkdir(parents=True, exist_ok=True)
        loc.write_text(edit(old_t, want), encoding="utf-8", newline="\n")
        got = tomllib.loads(loc.read_text(encoding="utf-8"))
        if got.get(KEY) != want or {k: v for k, v in got.items() if k != KEY} != {k: v for k, v in old.items() if k != KEY}: raise ValueError("the file does not read back as expected")
    except (OSError, ValueError) as e:
        try:
            if old_b is not None: loc.write_bytes(old_b)
            else: loc.unlink(missing_ok=True)
        except OSError: print(f"Stopped half-way ({e}). Undo: {undo_line}"); return 2
        print(f"Stopped ({e}); your file is restored. Nothing changed."); return 1
    print(f"Done: {say}. Undo: " + (undo_line if want is None else _py.cmd("tools/owner_scripts/3572_archive_cmd.py --undo")))
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--undo", action="store_true", help=f"remove {KEY} again")
    ap.add_argument("cmd", nargs="*", help="the archive command after --, with {session} or {title}")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, cmd=a.cmd, undo=a.undo))
