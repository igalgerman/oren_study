#!/usr/bin/env python3
"""Owner script (#1910, #1486, #1673): puts the new merge rule wording into CLAUDE.md and FLOW.md: a PR with review PASS / PASS-NOTES for its head and
green CI merges with no owner merge-OK card; rule-changing PRs and the hard stops still need the owner. Agents never run it.
Rules: already there -> nothing touched; backup first (outside the repo, paths printed); change nothing if the old text is not found exactly; undo is printed.
  --check  = dry run: changes NOTHING (no file, no backup) and says what it would change.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Run from the repo root: python3 tools/owner_scripts/1910_merge_rule_wording.py [--check]"""
import argparse, os, shutil, sys, time
from pathlib import Path

MARK = "(#1910)"
CLAUDE_OLD = "and the merge OK of a Tier R / `owner-merge` PR after its Opus review."
CLAUDE_NEW = ("and the merge OK of a PR that changes the rules themselves (CLAUDE.md, FLOW.md rules, permissions or settings files) or hits a hard stop. "
              "A PR with review PASS / PASS-NOTES for its head and green CI merges with no owner card, Tier R included (#1910, owner 4 Dec 2026); a failed review or red CI never merges; every merge is in the daily merged list.")
FLOW_OLD = "merges only after the owner's merge-OK for exactly that head (an owner_q answer record, `python3 tools/runner/owner_q.py gate #n` must print OPEN; #904, #1390)"
FLOW_NEW = ("merges like any PR once its review is PASS / PASS-NOTES for the head and CI is green, with no owner card (#1910); only a PR that changes the rules "
            "(CLAUDE.md, FLOW.md rules, permissions, settings), touches a hard stop (paid API beyond caps, hardware, external sends, force push, stable release, secrets) "
            "or carries `keep-owner` still needs the owner's merge-OK for exactly that head (an owner_q answer record, `python3 tools/runner/owner_q.py gate #n` must print OPEN; #904, #1390)")
EDITS = (("CLAUDE.md", CLAUDE_OLD, CLAUDE_NEW), ("FLOW.md", FLOW_OLD, FLOW_NEW))

def main(check=False, root=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = Path(root or Path(__file__).resolve().parents[2]); todo = []
    for name, old, new in EDITS:
        f = root / name
        try: cur = f.read_text(encoding="utf-8")
        except OSError: print(f"{f} not found. Nothing changed."); return 1
        if new in cur: continue
        if cur.count(old) != 1: print(f"{name}: the old wording was not found exactly once. Nothing changed."); return 1
        todo.append((f, cur, old, new))
    if not todo: print("Already done. Nothing changed."); return 0
    if check:
        for f, *_ in todo: print(f"CHECK: would back up {f.name} outside the repo and replace the merge-OK wording in it.")
        print("Nothing changed."); return 0
    stamp = time.strftime("%Y%m%d-%H%M%S"); bdir = Path(os.environ.get("OREN_HOME") or Path.home() / ".oren") / "backups"; baks = []
    try:
        bdir.mkdir(parents=True, exist_ok=True)
        for f, cur, old, new in todo:
            bak = bdir / f"{f.name}.{stamp}"; shutil.copy2(f, bak); baks.append((bak, f)); print(f"Backup: {bak}")
        for f, cur, old, new in todo: f.write_text(cur.replace(old, new), encoding="utf-8")
    except OSError as e:
        print(f"Stopped half-way ({type(e).__name__}). Undo: " + "; ".join(f"copy {b} back to {f}" for b, f in baks)); return 2
    print("Done. Undo: " + "; ".join(f"copy {b} back to {f}" for b, f in baks)); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
