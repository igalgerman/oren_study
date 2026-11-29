#!/usr/bin/env python3
# CI test (#1069): the game-health design doc keeps its promises. Static, no network, never prints play data.
# Checks: every check row has source/threshold/action/data; every build issue names Blocked by; the doc holds no private markers;
# the modules that read play data are in STRICT of test_no_playdata_to_github.py; .gitignore holds the private folder.
# Run: python3 tools/test_game_health_design.py
import re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "design" / "1069-game-health.md"
sys.path.insert(0, str(ROOT / "tools"))

def section(text, title):
    m = re.search(r"^## " + re.escape(title) + r".*?$(.*?)(?=^## |\Z)", text, re.S | re.M)
    return m.group(1) if m else ""

def rows(block):
    return [[c.strip() for c in l.strip().strip("|").split("|")] for l in block.splitlines()
            if l.startswith("|") and not re.match(r"^\|[\s\-|]+\|?$", l)]

def check(doc_text, private_names=()):
    bad = []
    # checks: ids S/E/C/K/N with all columns filled (header row = first row of each table)
    block = section(doc_text, "5. The checks")
    ids = set()
    for r in rows(block):
        if re.fullmatch(r"[SECKN]\d", r[0]):
            ids.add(r[0])
            if len(r) < 6 or any(not c for c in r): bad.append(f"check {r[0]}: a column is empty")
            elif not any(x in r[-1] for x in ("rollup", "coverage", "CI", "job log", "#1068", "HOME", "D1")): bad.append(f"check {r[0]}: no data location")
    for must in ("S1", "S3", "S4", "S5", "E1", "E2", "E3", "E4", "C1", "C2", "C3", "C4", "K1", "K2", "K3", "K4", "N1", "N2", "N3", "N4"):
        if must not in ids: bad.append(f"check {must} missing")
    # build issues: each row has a Blocked by cell and a Tests cell
    seen = set()
    for r in rows(section(doc_text, "11. Build issues")):
        if re.fullmatch(r"G\d+", r[0]):
            seen.add(r[0])
            if len(r) < 5 or not r[3] or not r[4]: bad.append(f"build issue {r[0]}: Blocked by or Tests empty")
    if len(seen) < 10: bad.append(f"only {len(seen)} build issues listed")
    # the privacy rules must be stated
    for phrase in ("sentinel", "closed template", "STRICT", "Red only", "zero tokens", "28 Nov"):
        if phrase.lower() not in doc_text.lower(): bad.append(f"doc does not mention '{phrase}'")
    # no private markers in the doc: family-id-shaped hex, session-id-shaped tokens, the owner's private names
    if re.search(r"\b[0-9a-f]{32}\b", doc_text): bad.append("a 32-hex family id in the doc")
    if re.search(r"\bsid[=: ]+[a-z0-9]{10}\b", doc_text): bad.append("a session id in the doc")
    for n in private_names:
        if n and n.lower() in doc_text.lower(): bad.append("a private name in the doc")
    return bad

def strict_ok():
    import test_no_playdata_to_github as T
    want = {"tools/game_health.py", "tools/game_health_sessions.py", "tools/runner/game_health_tick.py"}
    bad = [f"STRICT lacks {w}" for w in sorted(want - set(T.STRICT))]
    bad += [f"IGNORE_LINES lacks {x}" for x in ("game_health/", "game_health*.json") if x not in T.IGNORE_LINES]
    gi = (ROOT / ".gitignore").read_text().splitlines()
    bad += [f".gitignore lacks {x}" for x in ("game_health/", "game_health*.json") if x not in gi]
    return bad

def selftest():
    good = DOC.read_text(encoding="utf-8")
    assert check(good) == [], check(good)
    assert any("missing" in b for b in check(good.replace("| K3 |", "| X3 |")))          # a dropped check is caught
    assert any("32-hex" in b for b in check(good + "\n" + "a0" * 16))                    # a family id is caught
    assert any("private name" in b for b in check(good, ["Zebra"]) + check(good + " Zebra", ["Zebra"]))
    assert any("Blocked by" in b for b in check(re.sub(r"\| G4 \|(.*)\| G3 \|", r"| G4 |\1|  |", good)))

if __name__ == "__main__":
    selftest()
    names = []
    p = Path.home() / ".oren" / "private_names.txt"
    if p.is_file(): names = [l.strip() for l in p.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
    bad = check(DOC.read_text(encoding="utf-8"), names) + strict_ok()
    if bad:
        print("\n".join("FAIL " + b for b in bad)); sys.exit(1)
    print("ok: game health design holds")
