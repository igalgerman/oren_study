#!/usr/bin/env python3
"""#4067: the repo paragraph of owner script 3972 must not grow CLAUDE.md (PR #4059 made it 10705 chars, over the cap)."""
import importlib.util, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("s3972", ROOT / "tools/owner_scripts/3972_owner_scripts_rule.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")

grow = sum(len(new) - len(old) for old, new in m.REPO)
assert grow <= 0, f"script 3972 adds {grow} chars to CLAUDE.md (net must be <= 0)"
if m.MARK not in text:
    out = text
    for old, new in m.REPO:
        assert text.count(old) == 1, f"sentence not exactly once: {old[:50]}"
        out = out.replace(old, new)
    assert len(out) <= 10467, f"CLAUDE.md would be {len(out)} chars (max 10467)"
joined = " ".join(n for _, n in m.REPO)
for need in ("agents run", "ONE ready command", "--cmd", "to-do"):
    assert need in joined, f"rule part missing: {need}"
print("ok #4067 owner script 3972 keeps CLAUDE.md within its cap")
