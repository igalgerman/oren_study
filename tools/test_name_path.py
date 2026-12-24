#!/usr/bin/env python3
"""#5924: oren2/ci/kidname_check.py never prints a form of the name, also when a file PATH holds it. Dummy name only. Run: python3 tools/test_name_path.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "oren2" / "ci"))   # game-tree-ok: the unit under test is the game tree name check; the export leaves both behind together
import kidname_check as C

fs = {"he": "דגמא", "he_nikud": "דֻּגְמָא", "en": "Zzyzx"}
shown = C.shown("docs/zzyzx-דגמא.md", fs)
assert "zzyzx" not in shown.lower() and "דגמא" not in shown and shown.startswith("docs/"), shown
assert C.shown("docs/plain.md", fs) == "docs/plain.md"
print("ok test_name_path")
