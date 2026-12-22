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

# #3387 a zoomed-out PC session (page larger than screen, pixel ratio under 1) reaches the parent's digest
import tempfile
from pathlib import Path as _P
zev = [{"sid": "z", "i": 1, "t": 1, "k": "ss", "os": "Windows", "plat": "Win32", "scw": 1280, "sch": 720, "vw": 2400, "vh": 1300, "dpr": 0.5},
       {"sid": "z", "i": 2, "t": 2, "k": "mis", "m": "add-0"}, {"sid": "z", "i": 3, "t": 3, "k": "mdone", "m": "add-0"}]
_old = (PD.PL.fetch_day, PD.HOME); sent = []
PD.HOME = _P(tempfile.mkdtemp()); PD.PL.fetch_day = lambda g, d: (None, zev)
try: r = PD.run("2026-12-01", get=object(), send=lambda t: sent.append(t) or 1)
finally: PD.PL.fetch_day, PD.HOME = _old
assert r == "sent" and sent, r
print("ok: parent digest counts a zoomed-out PC session")

# #3895 an adult try-out session (ad:1 on an event) never reaches the parent's digest (#3388)
aev = [{"sid": "a", "i": 1, "t": 1, "k": "ss"}, {"sid": "a", "i": 2, "t": 2, "k": "mis", "m": "add-0", "ad": 1}, {"sid": "a", "i": 3, "t": 3, "k": "mdone", "m": "add-0", "ad": 1}]
_old = (PD.PL.fetch_day, PD.HOME); sent = []
PD.HOME = _P(tempfile.mkdtemp()); PD.PL.fetch_day = lambda g, d: (None, aev)
try: r = PD.run("2026-12-02", get=object(), send=lambda t: sent.append(t) or 1)
finally: PD.PL.fetch_day, PD.HOME = _old
assert r == "no-play" and not sent, r
print("ok: parent digest leaves adult try-outs out")
