#!/usr/bin/env python3
"""Owner one-time setup: link the private dot channel (#1899, #1486, #1673). Agents never run it. Writes dot_id (copied from roy_id), bot_id
(the bridge's own bot id) and dot_channel (the private channel's id) into the PRIVATE folder <OREN_HOME or ~/.oren>/slack (never in the repo).
Rules: backup first (outside the repo, path printed); change nothing if something is unexpected; undo is printed. Ids are typed hidden, never printed.
  --check  = dry run: changes NOTHING (no file, no backup, no prompt) and says which of the three files are present (no values printed).
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Run from the repo root: python3 tools/owner_scripts/1899_slack_dot_link.py [--check]"""
import argparse, getpass, os, re, shutil, sys, time
from pathlib import Path

USER = r"[UW][A-Z0-9]{6,}"; BOT = r"[UWB][A-Z0-9]{6,}"; CHAN = r"[CG][A-Z0-9]{6,}"
NAMES = ("dot_id", "bot_id", "dot_channel")

def folder(): return Path(os.environ.get("OREN_HOME") or Path.home() / ".oren") / "slack"

def rd(d, n):
    try: return (d / n).read_text(encoding="utf-8").strip()
    except OSError: return ""

def main(check=False, d=None, ask=getpass.getpass):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    d = d or folder(); roy = rd(d, "roy_id")
    have = {n: rd(d, n) for n in NAMES}
    for n in NAMES: print(f"  {n}: {'present' if have[n] else 'MISSING'}")
    if not re.fullmatch(USER, roy): print("roy_id is missing or unexpected: run 1873_slack_dot_id.py first. Nothing changed."); return 1
    if all(have.values()): print("Already done. Nothing changed."); return 0
    if check: print(f"CHECK: would back up {d}, copy roy_id to dot_id, ask for the missing of bot_id and dot_channel, write them. Nothing changed."); return 0
    new = {}
    if not have["dot_id"]: new["dot_id"] = roy
    for n, pat, label in (("bot_id", BOT, "the bridge's own bot id (auth.test of our token)"), ("dot_channel", CHAN, "the private dot channel id (channel details, bottom)")):
        if have[n]: continue
        v = ask(f"{label}: ").strip()
        if not re.fullmatch(pat, v): print(f"That does not look like {n}. Nothing changed."); return 1
        new[n] = v
    dot = new.get("dot_id") or have["dot_id"]; bot = new.get("bot_id") or have["bot_id"]
    if dot == bot or dot == rd(d, "owner_id") or bot == rd(d, "owner_id"):    # an echo of the bridge or the owner must never be the dot
        print("dot_id, bot_id and owner_id must all differ. Nothing changed."); return 1
    bak = None
    if d.is_dir() and any(d.iterdir()):
        bak = d.with_name(f"slack.bak-{time.strftime('%Y%m%d-%H%M%S')}"); shutil.copytree(d, bak); print(f"Backup: {bak}")
    try:
        d.mkdir(parents=True, exist_ok=True)
        for n, v in new.items():
            (d / n).write_text(v + "\n", encoding="utf-8")
            try: (d / n).chmod(0o600)
            except OSError: pass
    except OSError as e:
        print(f"Stopped half-way ({type(e).__name__}). Undo: {'restore ' + str(bak) if bak else 'delete ' + ', '.join(new)}"); return 2
    print("Done. Undo: delete " + ", ".join(str(d / n) for n in new) + (f" (or restore {bak})" if bak else "")); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
