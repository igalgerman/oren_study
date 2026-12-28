#!/usr/bin/env python3
"""#5924: oren2/ci/kidname_check.py never prints a form of the name, also when a file PATH holds it. Dummy name only. Run: python3 tools/test_name_path.py"""
import sys
from pathlib import Path
CI = Path(__file__).resolve().parents[1] / "oren2" / "ci"   # game-tree-ok: the unit under test is the game's own name check; skipped without the game tree
if not (CI / "kidname_check.py").exists():
    print("skip #5924 name path: no game tree here"); sys.exit(0)
sys.path.insert(0, str(CI))
import kidname_check as C

fs = {"he": "דגמא", "he_nikud": "דֻּגְמָא", "en": "Zzyzx"}
shown = C.shown("docs/zzyzx-דגמא.md", fs)
assert "zzyzx" not in shown.lower() and "דגמא" not in shown and shown.startswith("docs/"), shown
assert C.shown("docs/plain.md", fs) == "docs/plain.md"
print("ok test_name_path")
