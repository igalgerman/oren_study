#!/usr/bin/env python3
"""Owner one-time setup: trust the dot's ONE Slack account (#1873, #1486, #1673). Agents never run it. Writes the file roy_id in the PRIVATE folder
<OREN_HOME or ~/.oren>/slack (never in the repo). Tiers T0/T1 only, never shell; a dot message never counts as owner approval.
Rules: backup first (outside the repo, path printed); change nothing if something is unexpected; undo is printed.
  --check  = dry run: changes NOTHING (no file, no backup, no prompt) and says whether roy_id is present (no value printed).
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Run from the repo root: python3 tools/owner_scripts/1873_slack_dot_id.py [--check]"""
import argparse, getpass, os, re, shutil, sys, time
from pathlib import Path

PAT = r"[UW][A-Z0-9]{6,}"

def folder(): return Path(os.environ.get("OREN_HOME") or Path.home() / ".oren") / "slack"

def main(check=False):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    d = folder(); f = d / "roy_id"
    try: cur = f.read_text(encoding="utf-8").strip()
    except OSError: cur = ""
    print(f"  roy_id: {'present' if re.fullmatch(PAT, cur) else 'MISSING' if not cur else 'UNEXPECTED (not a Slack user id)'}")
    if cur and not re.fullmatch(PAT, cur): print("The existing file is unexpected. Nothing changed."); return 1
    if cur: print("Already done. Nothing changed."); return 0
    if check: print(f"CHECK: would ask for the dot's Slack user id (starts with U), back up {d} first, write {f}. Nothing changed."); return 0
    if not sys.stdin.isatty(): print("No terminal to type the id into. Nothing changed."); return 1
    v = getpass.getpass("The dot's Slack user id (starts with U): ").strip()
    if not re.fullmatch(PAT, v): print("That does not look like a Slack user id. Nothing changed."); return 1
    for n in ("owner_id", "bot_id"):      # the dot's account must be neither the owner nor the bridge's own bot (an echo would be trusted / loop)
        try: same = (d / n).read_text(encoding="utf-8").strip() == v
        except OSError: same = False
        if same: print(f"That id is the same as {n}. Nothing changed."); return 1
    bak = None
    if d.is_dir() and any(d.iterdir()):
        bak = d.with_name(f"slack.bak-{time.strftime('%Y%m%d-%H%M%S')}"); shutil.copytree(d, bak); print(f"Backup: {bak}")
    try:
        d.mkdir(parents=True, exist_ok=True); f.write_text(v + "\n", encoding="utf-8")
        try: f.chmod(0o600)
        except OSError: pass
    except OSError as e:
        print(f"Stopped half-way ({type(e).__name__}). Undo: {'restore ' + str(bak) if bak else 'delete ' + str(f)}"); return 2
    print(f"Done. Undo: delete {f}" + (f" (or restore {bak})" if bak else "")); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
