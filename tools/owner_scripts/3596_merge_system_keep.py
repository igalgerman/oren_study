#!/usr/bin/env python3
"""#3596 owner script: in CLAUDE.md 'Owner load', narrow the merge-system KEEP class to changes that LOOSEN a gate. Agents never run it.
Backs up CLAUDE.md first (outside the repo), changes nothing if the section is not found, prints the undo.
  --check  = dry run: changes nothing, prints what it would do.
Run from the repo root: python3 tools/owner_scripts/3596_merge_system_keep.py [--check]"""
import argparse, shutil, sys, tempfile
from pathlib import Path
ANCHOR = "- Only these reach the owner (KEEP):"
MARK = "(#3596, owner 11 Dec 2026)"
LINE = ("- Merge system (#3596, owner 11 Dec 2026): of the merge system (approval rules, merge guard, approver, merge-OK, owner questions) only a change that LOOSENS a gate "
        "(fewer checks, a weaker refusal, a wider auto-run, a new way to merge or to answer for the owner) is a KEEP card. Tightening, tests, alarms and docs are decided by the Opus approver "
        "(kind `approval-tightening`, `docs/agents/owner-only-areas.md`) and listed in the weekly round as a notice he can override. A merge OK he gave for a head carries to a new head "
        "that only merged main when the PR's own diff is the same. The cards left for a day are ONE table in the daily owner round, one answer per row.\n")

def main(check=False, root=None):
    """-> 0 done / already done, 1 nothing changed (reason printed)."""
    f = Path(root or ".") / "CLAUDE.md"
    try: txt = f.read_text(encoding="utf-8")
    except OSError: print("CLAUDE.md not found. Nothing changed."); return 1
    if MARK in txt: print("Already done."); return 0
    lines = txt.split("\n")
    at = [i for i, l in enumerate(lines) if l.startswith(ANCHOR)]
    if len(at) != 1: print("The KEEP line of 'Owner load' was not found exactly once. Nothing changed."); return 1
    if check: print(f"CHECK: would back up CLAUDE.md and add one line after the KEEP line ({LINE[:60]}...). Nothing changed."); return 0
    bak = Path(tempfile.mkdtemp(prefix="claude-md-bak-")) / "CLAUDE.md"; shutil.copy2(f, bak); print("Backup:", bak)
    lines.insert(at[0] + 1, LINE.rstrip("\n"))
    f.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"Done. Undo: copy {bak} back to CLAUDE.md"); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
