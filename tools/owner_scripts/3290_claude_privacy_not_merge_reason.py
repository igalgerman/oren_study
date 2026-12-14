#!/usr/bin/env python3
"""#3290 owner script: CLAUDE.md 'Owner load' says the kid's privacy is no reason for the owner's merge OK any more (owner order, 10 Dec 2026). Agents never run it.
Backs up CLAUDE.md first (outside the repo), changes nothing if the section is not found, prints the undo.
  --check  = dry run: changes nothing, prints what it would do.
Run from the repo root: python3 tools/owner_scripts/3290_claude_privacy_not_merge_reason.py [--check]"""
import argparse, shutil, sys, tempfile
from pathlib import Path
ANCHOR = "- Only these reach the owner (KEEP): money or paid limits, secrets/keys/logins, the kid's privacy, irreversible deletes,"
MARK = "(#3290)"
LINE = ("- Kid privacy is no reason for the owner's merge OK (#3290, owner 10 Dec 2026): a PR touching only play-log events, the play-data guard or the privacy scrub goes to the "
        "Opus approver like other Tier R PRs. The rules that play data and the kid's name never go to GitHub, and their CI checks, are unchanged.\n")
# #3689: CLAUDE.md has a size cap (tools/runner/startup.py), so the same run also cuts examples, paths and parentheticals nearby. No rule clause, no
# "who decides" and nothing about what reaches the owner is cut. A wording that is not there exactly once stays as it is.
TRIMS = ((" (Git Bash has no tz database and prints UTC)", ""), (" (the nightly retro reports hit/miss)", ""), (" (example: `tests/walk.test.js`)", ""),
         (" (the detail can be recomputed with the read key)", ""), (" (merged? deployed? live? the window gone?)", ""), (" (resumable, ~700 new sentences/day)", ""),
         (" (injects the parts into the core and writes `index.html` and `cf/public/index.html`)", ""))   # game-tree-ok: only wording of CLAUDE.md

def trimmed(txt):
    """Pure: txt with each TRIMS wording cut once."""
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
    if check: print("CHECK: would back up CLAUDE.md and add one line after the KEEP line of 'Owner load' and cut examples and parentheticals nearby (stays within the size cap). Nothing changed."); return 0
    bak = Path(tempfile.mkdtemp(prefix="claude-md-bak-")) / "CLAUDE.md"; shutil.copy2(f, bak); print("Backup:", bak)
    i = txt.index(ANCHOR); j = txt.index("\n", i) + 1
    f.write_text(trimmed(txt[:j] + LINE + txt[j:]), encoding="utf-8", newline="\n")
    print(f"Done. Undo: copy {bak} back to CLAUDE.md"); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
