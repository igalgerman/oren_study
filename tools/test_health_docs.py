#!/usr/bin/env python3
"""#1224 (H14 of docs/design/1068-system-health.md): the System health docs keep their promises. Static, no network, never reads the game tree.
python3 tools/test_health_docs.py
Checks: (a) FLOW.md has the section '## System health (#1068)', it names the health modules and config.toml, and every repo path in backticks
exists; (b) HOWTO.md has the Hebrew health paragraph with the word ישן and says there is no step; (c) no play-data wording in the section,
the paragraph or the design doc; (d) every markdown link in the section resolves to a file."""
import re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TITLE = "## System health (#1068)"
MUST_NAME = ["tools/runner/health.py", "tools/runner/health_act.py", "tools/runner/health_regress.py", "tools/runner/bench.py",
             ".github/workflows/bench.yml", "tools/runner/health_revert.py", "tools/runner/health_score.py", "config.toml",
             "docs/design/1068-system-health.md"]
# Repo files that this doc check needs to exist (created by the H9-H13 parts of the same change); paths in backticks that start like these must exist.
PATH_RE = re.compile(r"^(?:tools|docs|\.github)/[\w./-]+$")
# Play DATA, not the words "no play data" (the design doc says that on purpose). Each pattern is a way raw data would be written down:
FORBIDDEN = [
    (re.compile(r"\.oren/", re.I), "path into the private play-data folder"),
    (re.compile(r"\b\d+(?:\.\d+)?\s*(?:minutes|min)\s*(?:per|a|/)\s*day\b", re.I), "a number of minutes per day (a play number)"),
    (re.compile(r"kid'?s answers?:", re.I), "the kid's answers written out"),
    (re.compile(r"\b(?:playlog|play log)\b[^.\n]{0,40}\b(?:shows|says|has)\b", re.I), "a finding quoted from the play log"),
    (re.compile(r"session recordings?\s*[:=]", re.I), "a session recording given as data"),
]

def section(text, title=TITLE):
    m = re.search(r"^" + re.escape(title) + r"\s*$(.*?)(?=^## |\Z)", text, re.S | re.M)
    return m.group(1) if m else None

def howto_paragraph(text):
    for para in re.split(r"\n\s*\n", text):
        if "ישן" in para and "בריאות" in para: return para
    return None

def check_section(sec, root=ROOT, must=MUST_NAME):
    """sec = the text of a doc that must name every file of `must`, keep its backtick paths real and its links resolving. FLOW.md holds the short pointer
    (it is size-capped, tools/runner/startup.py); the details are docs/agents/flow-health.md."""
    bad = []
    if sec is None: return ["FLOW.md: section '" + TITLE + "' is missing"]
    for name in must:
        if name not in sec: bad.append(f"section does not name {name}")
    for code in re.findall(r"`([^`\n]+)`", sec):
        token = code.split()[-1] if code.split()[:1] == ["python3"] else code
        if PATH_RE.match(token) and not (root / token).exists(): bad.append(f"named file does not exist: {token}")
    for text, target in re.findall(r"\[([^\]]*)\]\(([^)]+)\)", sec):
        t = target.split("#")[0]
        if t and not re.match(r"[a-z]+://", t) and not (root / t).exists(): bad.append(f"link does not resolve: {target}")
    if not (1 <= len([l for l in sec.strip().splitlines() if l.strip()]) <= 24): bad.append("section is not short (1-24 lines)")
    return bad

def check_howto(par):
    if par is None: return ["HOWTO.md: the Hebrew health paragraph is missing"]
    bad = []
    if "ישן" not in par: bad.append("HOWTO paragraph lacks the word ישן")
    if not re.search(r"אין (?:שום )?צעד", par): bad.append("HOWTO paragraph does not say there is no step")
    if not re.search(r"[֐-׿]", par): bad.append("HOWTO paragraph is not Hebrew")
    return bad

def check_words(label, text):
    return [f"{label}: {why}" for rx, why in FORBIDDEN if rx.search(text)]

def self_test():
    """the checkers must reject bad samples (negative test)"""
    bad_sec = TITLE + "\n- uses `tools/runner/nonexistent_health_x.py` and [x](docs/none.md); `.oren/play/day.json`: 42 minutes per day\n"
    errs = check_section(section("## a\nx\n\n" + bad_sec))
    assert any("does not exist" in e for e in errs) and any("does not resolve" in e for e in errs) and any("does not name" in e for e in errs), errs
    assert check_section(None)
    assert len(check_words("t", bad_sec)) >= 2
    assert not check_words("t", "A finding is a conclusion with no play data and no numbers.")
    assert check_howto("בריאות המערכת: צריך להגדיר משהו"), "paragraph without ישן must fail"
    assert check_howto(None)
    assert not check_howto("כרטיס בריאות. ישן = הנתונים ישנים. אין שום צעד בשבילך.")

def main():
    self_test()
    bad = []
    flow = (ROOT / "FLOW.md").read_text(encoding="utf-8")
    sec = section(flow)
    bad += check_section(sec, must=["config.toml", "docs/agents/flow-health.md", "health_act.py", "health_regress.py", "bench.py", "health_revert.py", "health_score.py"])
    bad += check_words("FLOW.md section", sec or "")
    detail = ROOT / "docs" / "agents" / "flow-health.md"
    if not detail.exists(): bad.append("docs/agents/flow-health.md is missing")
    else:
        dt = detail.read_text(encoding="utf-8")
        bad += check_section(dt.split("\n", 1)[1] if "\n" in dt else dt)
        bad += check_words("flow-health.md", dt)
    par = howto_paragraph((ROOT / "HOWTO.md").read_text(encoding="utf-8"))
    bad += check_howto(par)
    bad += check_words("HOWTO paragraph", par or "")
    design = ROOT / "docs" / "design" / "1068-system-health.md"
    if not design.exists(): bad.append("design doc missing")
    else: bad += check_words("design doc", design.read_text(encoding="utf-8"))
    if bad:
        print("FAIL: " + str(len(bad)) + " problem(s)")
        for b in bad: print("  - " + b)
        sys.exit(1)
    print("OK test_health_docs")

if __name__ == "__main__":
    main()
