#!/usr/bin/env python3
"""#1607 owner script (run by the owner, never by agents): updates the 'Owner load' rule in CLAUDE.md for agent merge approval.
Backs up CLAUDE.md first (CLAUDE.md.bak-1607), changes NOTHING if the expected line is not found exactly once or is already updated,
and prints how to undo: copy CLAUDE.md.bak-1607 back over CLAUDE.md. Run from the repo root: python3 tools/owner_scripts/1607_owner_load.py"""
import shutil, sys
from pathlib import Path
F = Path("CLAUDE.md")
OLD = "and the merge OK of a Tier R / `owner-merge` PR after its Opus review."
NEW = ("and changes to the approval rules themselves (merge guard, approver, Tier R list, owner questions and answer recording). "
       "A Tier R / `owner-merge` PR with none of the KEEP items is approved by a separate Opus approver run bound to the exact head (#1607, `tools/runner/approver.py`); "
       "any new commit voids it, and `python3 tools/runner/approver.py digest` lists what was approved for him.")
if not F.exists(): sys.exit("CLAUDE.md not found: run from the repo root. Nothing changed.")
t = F.read_text(encoding="utf-8")
if "approver.py" in t: sys.exit("Already updated. Nothing changed.")
if t.count(OLD) != 1: sys.exit(f"Expected line found {t.count(OLD)} times (need exactly 1). Nothing changed.")
shutil.copy(F, "CLAUDE.md.bak-1607")
F.write_text(t.replace(OLD, NEW), encoding="utf-8")
print("Done. Backup: CLAUDE.md.bak-1607. Undo: copy CLAUDE.md.bak-1607 back over CLAUDE.md.")
