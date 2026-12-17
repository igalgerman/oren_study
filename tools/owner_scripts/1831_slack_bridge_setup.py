#!/usr/bin/env python3
"""Owner one-time setup for the Slack bridge (#1831, #1486, #1673). Agents never run it. Stores the Slack bot token, app-level token and the
owner's Slack user id in the PRIVATE folder <OREN_HOME or ~/.oren>/slack (never in the repo; typed with no echo, never printed).
Rules: already complete -> nothing is touched; backup first (outside the repo, path printed); change nothing if something is unexpected; undo is printed.
  --check  = dry run: changes NOTHING (no file, no backup, no prompt) and says which of the three pieces are present (names only, no values).
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Run from the repo root: python3 tools/owner_scripts/1831_slack_bridge_setup.py [--check]"""
import argparse, getpass, os, re, shutil, sys, time
from pathlib import Path

PIECES = (("bot_token", r"xoxb-[\w-]{10,}", "bot token (starts with xoxb-)"),
          ("app_token", r"xapp-[\w-]{10,}", "app-level token (starts with xapp-)"),
          ("owner_id", r"[UW][A-Z0-9]{6,}", "your Slack member id (starts with U)"))

def home(): return Path(os.environ.get("OREN_HOME") or Path.home() / ".oren")
def folder(): return home() / "slack"
# #1855: the token files that already exist on the owner's PC count too (relative to the private home), besides the script's own names
ALT = {"bot_token": ("slack-poc/token.txt",), "app_token": ("app-token.txt",)}

def have(d):
    out = {}
    for name, pat, _ in PIECES:
        out[name] = False
        for f in (d / name, *(home() / a for a in ALT.get(name, ()))):
            try: v = f.read_text(encoding="utf-8").strip()
            except OSError: continue
            if re.fullmatch(pat, v): out[name] = True; break
    return out

def main(check=False):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    d = folder(); st = have(d); missing = [p for p in PIECES if not st[p[0]]]
    for name, _, _ in PIECES: print(f"  {name}: {'present' if st[name] else 'MISSING'}")
    if not missing: print("Already done. Nothing changed."); return 0
    if check: print(f"CHECK: would ask for {len(missing)} value(s) with no echo, back up {d} first, write them with owner-only rights. Nothing changed."); return 0
    if not sys.stdin.isatty(): print("No terminal to type the values into. Nothing changed."); return 1
    vals = {}
    for name, pat, what in missing:
        v = getpass.getpass(f"{what}: ").strip()
        if not re.fullmatch(pat, v): print(f"That does not look like the {what}. Nothing changed."); return 1
        vals[name] = v
    bak = None
    if d.is_dir() and any(d.iterdir()):
        bak = d.with_name(f"slack.bak-{time.strftime('%Y%m%d-%H%M%S')}"); shutil.copytree(d, bak); print(f"Backup: {bak}")
    d.mkdir(parents=True, exist_ok=True)
    try:
        for name, v in vals.items():
            p = d / name; p.write_text(v + "\n", encoding="utf-8")
            try: p.chmod(0o600)
            except OSError: pass
    except OSError as e:
        print(f"Stopped half-way ({type(e).__name__}). Undo: {'restore ' + str(bak) if bak else 'delete ' + str(d)}"); return 2
    print(f"Done. Undo: {'delete ' + str(d) + ' and rename ' + str(bak) + ' back to slack' if bak else 'delete ' + str(d)}")
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
