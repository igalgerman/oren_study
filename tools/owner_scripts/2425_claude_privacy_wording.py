#!/usr/bin/env python3
"""#2425 owner script: add the private-channel wording to the privacy section of CLAUDE.md. Agents never run it.
Backs up CLAUDE.md first (outside the repo), changes nothing if the section is not found, prints the undo.
  --check  = dry run: changes nothing, prints what it would do.
Run from the repo root: python3 tools/owner_scripts/2425_claude_privacy_wording.py [--check]"""
import argparse, shutil, sys, tempfile
from pathlib import Path
ANCHOR = "## Play data never goes to GitHub (#786)"
MARK = "(#2425)"
LINE = ("- Where data is allowed (#2425): the kid's name and play data may appear in private reports and on private Slack channels on the bridge allow-list "
        "(`private_channels`, checked live as private at post time); only the PUBLIC GitHub repo, and any public channel, must stay neutral. Secrets and dollars are forbidden everywhere.\n")

def main(check=False, root=None):
    """-> 0 done / already done, 1 nothing changed (reason printed)."""
    f = Path(root or ".") / "CLAUDE.md"
    try: txt = f.read_text(encoding="utf-8")
    except OSError: print("CLAUDE.md not found. Nothing changed."); return 1
    if MARK in txt: print("Already done."); return 0
    if ANCHOR not in txt: print("Privacy section not found. Nothing changed."); return 1
    if check: print(f"CHECK: would back up CLAUDE.md and add one line under '{ANCHOR}'. Nothing changed."); return 0
    bak = Path(tempfile.mkdtemp(prefix="claude-md-bak-")) / "CLAUDE.md"; shutil.copy2(f, bak); print("Backup:", bak)
    head, tail = txt.split(ANCHOR, 1); i = tail.find("\n## ")
    sec, rest = (tail, "") if i < 0 else (tail[:i + 1], tail[i + 1:])
    f.write_text(head + ANCHOR + sec.rstrip("\n") + "\n" + LINE + ("\n" + rest if rest else ""), encoding="utf-8", newline="\n")
    print(f"Done. Undo: copy {bak} back to CLAUDE.md"); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
