#!/usr/bin/env python3
"""#3290 owner script: CLAUDE.md 'Owner load' says the kid's privacy is no reason for the owner's merge OK any more (owner order, 10 Dec 2026). Agents never run it.
Backs up CLAUDE.md first (outside the repo), changes nothing if the section is not found, prints the undo.
  --check  = dry run: changes nothing, prints what it would do.
Run from the repo root: python3 tools/owner_scripts/3290_claude_privacy_not_merge_reason.py [--check]"""
import argparse, shutil, sys, tempfile
from pathlib import Path
ANCHOR = "- Only these reach the owner (KEEP): money or paid limits, secrets/keys/logins, the kid's privacy, irreversible deletes,"
MARK = "(#3290)"
LINE = ("- Kid privacy is no reason for the owner's merge OK (#3290, owner 10 Dec 2026): such PRs go to the Opus approver; "
        "the privacy rules and their CI checks are unchanged.\n")
# #3537: CLAUDE.md has a size cap (tools/runner/startup.py), so the same change also shortens nearby wording (no rule changes): the file never grows
TRIMS = ((" (Git Bash has no tz database and prints UTC)", ""), (" (the nightly retro reports hit/miss)", ""), (" (the list: `oren2/kidname.json`)", ""), (" (example: `tests/walk.test.js`)", ""), ("; the orchestrator decides inside the bounds", ""), (" (merged? deployed? live? the window gone?)", ""))   # game-tree-ok: only wording of CLAUDE.md, nothing is read from the game tree

def trimmed(txt):
    """Pure: txt with each TRIMS wording shortened once (a wording that is not there exactly once stays as it is)."""
    for old, new in TRIMS:
        if txt.count(old) == 1: txt = txt.replace(old, new)
    return txt

def main(check=False, root=None):
    """-> 0 done / already done, 1 nothing changed (reason printed)."""
    f = Path(root or ".") / "CLAUDE.md"
    try: txt = f.read_text(encoding="utf-8")
    except OSError: print("CLAUDE.md not found. Nothing changed."); return 1
    if MARK in txt: print("Already done."); return 0
    if txt.count(ANCHOR) != 1: print("Owner-load KEEP line not found exactly once. Nothing changed."); return 1
    if check: print("CHECK: would back up CLAUDE.md and add one line after the KEEP line of 'Owner load' and shorten nearby wording (never longer than before). Nothing changed."); return 0
    bak = Path(tempfile.mkdtemp(prefix="claude-md-bak-")) / "CLAUDE.md"; shutil.copy2(f, bak); print("Backup:", bak)
    i = txt.index(ANCHOR); j = txt.index("\n", i) + 1
    new = trimmed(txt[:j] + LINE + txt[j:])
    f.write_text(new, encoding="utf-8", newline="\n")
    print(f"Done. Undo: copy {bak} back to CLAUDE.md"); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__": sys.exit(main(check=parse(sys.argv[1:]).check))
