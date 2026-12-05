#!/usr/bin/env python3
"""Owner script (#2422): change the rule "agents never run an owner script" to "an agent runs one only through tools/runner/script_gate.py after an independent Opus approver approves; else it is an owner card".
Edits the repo CLAUDE.md and ~/.claude/CLAUDE.md (adds a short block). Agents never run THIS script (it edits instruction files: never eligible for the gate).
  --check = dry run: changes NOTHING and prints what it would do. Any other flag stops with exit 2 BEFORE any change.
Backup first: <file>.bak-2422 next to each file. Undo: copy each .bak-2422 back over the file (or run with --undo).
Run from the repo root: python3 tools/owner_scripts/2422_script_gate_rule.py [--check | --undo]"""
import argparse, shutil, sys
from pathlib import Path
OLD = "The agents never run it."
NEW = "Agents run it only through `tools/runner/script_gate.py` after an independent Opus approver approves it (#2422); no approval = it stays an owner card. Scripts that edit CLAUDE.md/settings, show a secret, or touch money, privacy, irreversible deletes or force pushes are never auto-run."
MARK = "script_gate.py"
BLOCK = "\n## Owner scripts (#2422)\n- " + NEW + "\n"

def targets():
    return [("repo CLAUDE.md", Path("CLAUDE.md"), True), ("user CLAUDE.md", Path.home() / ".claude" / "CLAUDE.md", False)]

def main(check=False, undo=False):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    plan = []
    for name, p, must in targets():
        if not p.exists():
            if must: print(f"{name} not found at {p} (run from the repo root). Nothing changed."); return 1
            plan.append((name, p, None)); continue                      # no user file: nothing to edit there
        t = p.read_text(encoding="utf-8")
        if undo:
            b = p.with_name(p.name + ".bak-2422")
            if not b.exists(): print(f"no backup for {name}. Nothing changed."); return 1
            plan.append((name, p, b.read_text(encoding="utf-8"))); continue
        if MARK in t: plan.append((name, p, t)); continue               # already done
        if must and OLD not in t: print(f"{name}: the expected sentence '{OLD}' is not there. Nothing changed."); return 1
        plan.append((name, p, t.replace(OLD, NEW, 1) if must else t.rstrip("\n") + "\n" + BLOCK))
    for name, p, new in plan:
        if new is None: print(f"{name}: not present, skipped.")
        else: print(f"{name}: {'would ' if check else ''}{'restore the backup' if undo else 'say that agents may run approved scripts via script_gate.py'}")
    if check: print("CHECK: Nothing changed."); return 0
    for name, p, new in plan:
        if new is None or (not undo and new == p.read_text(encoding="utf-8")): continue
        if not undo: shutil.copy2(p, p.with_name(p.name + ".bak-2422")); print(f"Backup: {p.name}.bak-2422")
        p.write_text(new, encoding="utf-8")
    print("Done. Undo: python3 tools/owner_scripts/2422_script_gate_rule.py --undo (or copy each .bak-2422 back)."); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing"); ap.add_argument("--undo", action="store_true", help="restore the backups")
    return ap.parse_args(argv)

if __name__ == "__main__":
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, undo=a.undo))
