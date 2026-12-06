#!/usr/bin/env python3
# CI test (#2619): the pause/resume acceptance proof plan keeps its promises. Static, no network, no play data.
# Run: python3 tools/test_proof_plan_2619.py
import re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "design" / "2619-pause-resume-proof-plan.md"

def section(text, title):
    m = re.search(r"^## " + re.escape(title) + r".*?$(.*?)(?=^## |\Z)", text, re.S | re.M)
    return m.group(1) if m else ""

def rows(block):
    return [[c.strip() for c in l.strip().strip("|").split("|")] for l in block.splitlines()
            if l.startswith("|") and not re.match(r"^\|[\s\-|]+\|?$", l)][1:]

def check(text):
    bad = []
    dep = rows(section(text, "Deployed?"))
    names = " ".join(r[0] for r in dep)
    for k in ("2330", "2424", "2426"):
        if k not in names:
            bad.append("deployed table misses " + k)
    for r in dep:
        if len(r) < 3 or not re.search(r"not deployed|deployed", r[1], re.I) or not r[2]:
            bad.append("deployed row without verdict+evidence: " + r[0])
    steps = rows(section(text, "Walkthrough"))
    if len(steps) < 6:
        bad.append("walkthrough needs >= 6 steps")
    for r in steps:
        if len(r) < 5 or not all(r[:5]):
            bad.append("step without owner/checkpoint/expected: " + (r[0] if r else "?"))
    body = " ".join(" ".join(r) for r in steps).lower()
    for w in ("sent", "seen", "applied", "restore"):
        if w not in body:
            bad.append("walkthrough never mentions " + w)
    if "owner decision" not in section(text, "Part 2").lower():
        bad.append("Part 2 not listed as an owner decision")
    return bad

if __name__ == "__main__":
    if not DOC.is_file():
        print("FAIL: missing " + str(DOC)); sys.exit(1)
    bad = check(DOC.read_text(encoding="utf-8"))
    print("\n".join("FAIL: " + b for b in bad) or "ok")
    sys.exit(1 if bad else 0)
