#!/usr/bin/env python3
# #3122: an arcade round left early (mleft of an arc-* id) never makes the parent's "stuck in" line. Run: python3 tools/test_parent_digest_arcade.py
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import parent_digest as PD

ev = [{"k": "mis", "m": "add-0"}, {"k": "mdone", "m": "add-0"}, {"k": "mis", "m": "arc-mole"}, {"k": "mleft", "m": "arc-mole", "sec": 9, "why": "back"}]
l = PD.digest(ev)
assert "arc-mole" not in l[1] and l[1] == "לא נתקע היום", l
ev2 = ev + [{"k": "mleft", "m": "add-0", "why": "back"}]
assert "add-0" in PD.digest(ev2)[1] and "arc-mole" not in PD.digest(ev2)[1], PD.digest(ev2)
print("ok: parent digest arcade")
