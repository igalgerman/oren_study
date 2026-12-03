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

def docs_check(files, private_names=()):
    """G13: the game-health text in FLOW.md, HOWTO.md and docs/agents/cloud-tasks.md. files = {name: text}. -> problems.
    FLOW.md's Observer pointer names 'game health' (FLOW.md is size-capped) and docs/agents/flow-observer.md has the section 'Game health (#1069)'
    pointing to docs/agents/flow-game-health.md; HOWTO.md has the Hebrew line (mentions the page and `ישן`, and says there is no owner step); every repo path
    named in those texts exists; none of them holds a private marker (family-id hex, session-id token, a private name)."""
    bad = []
    if "game health" not in section(files.get("FLOW.md", ""), "Observer").lower(): bad.append("FLOW.md Observer pointer does not name 'game health'")
    flow = section(files.get("docs/agents/flow-observer.md", ""), "Game health (#1069)")
    if not flow: bad.append("flow-observer.md has no section 'Game health (#1069)'")
    elif "docs/agents/flow-game-health.md" not in flow: bad.append("flow-observer.md game-health section does not point to docs/agents/flow-game-health.md")
    flow += "\n" + files.get("docs/agents/flow-game-health.md", "")   # FLOW.md is size-capped (startup): the details live in the pointed-to file
    how = section(files.get("HOWTO.md", ""), "Game health page (#1069)")
    cloud = section(files.get("docs/agents/cloud-tasks.md", ""), "Game health weekly")
    for must in ("game_health_tick", "/api/log/health", "red only", "docs/design/1069-game-health.md", "tools/game_health_file.py", "weekly"):
        if flow and must.lower() not in flow.lower(): bad.append(f"FLOW.md game-health section lacks '{must}'")
    if not how: bad.append("HOWTO.md has no section 'Game health page (#1069)'")
    elif "ישן" not in how or "/api/log/health" not in how: bad.append("HOWTO.md line must say what the page is and what ישן means")
    elif "אין כאן שום פעולה שלך" not in how or re.search(r"owner step|OWNER-ACTION|[A-Za-z]{4,} [A-Za-z]{4,}", how, re.I): bad.append("HOWTO.md game-health line must say 'אין כאן שום פעולה שלך' (Hebrew only, no owner step)")
    if not cloud: bad.append("cloud-tasks.md has no section 'Game health weekly'")
    for name, txt in (("FLOW.md", flow), ("HOWTO.md", how), ("cloud-tasks.md", cloud)):
        for pth in set(re.findall(r"`((?:docs|tools|oren2)/[A-Za-z0-9_./\-]+\.(?:md|py|js|json))`", txt)) | set(re.findall(r"\]\(((?:docs|tools)/[^)#]+)\)", txt)):
            if pth.startswith("oren2/") and not (ROOT / "oren2").is_dir(): continue   # the 'without the game tree' CI pass (rm -rf oren2); game-tree-ok (#1378): guarded, skipped when oren2/ is absent
            if not (ROOT / pth).exists(): bad.append(f"{name}: the path {pth} does not exist")
        if re.search(r"\b[0-9a-f]{32}\b", txt): bad.append(f"{name}: a 32-hex family id")
        if re.search(r"\bsid[=: ]+[a-z0-9]{10}\b", txt): bad.append(f"{name}: a session id")
        for n in private_names:
            if n and n.lower() in txt.lower(): bad.append(f"{name}: a private name")
    return bad

def read_docs():
    return {n: (ROOT / n).read_text(encoding="utf-8") for n in ("FLOW.md", "HOWTO.md", "docs/agents/cloud-tasks.md", "docs/agents/flow-observer.md", "docs/agents/flow-game-health.md")}

def selftest():
    docs = read_docs()
    assert docs_check(docs) == [], docs_check(docs)
    assert any("no section" in b for b in docs_check({**docs, "docs/agents/flow-observer.md": docs["docs/agents/flow-observer.md"].replace("## Game health (#1069)", "## Other")}))
    assert any("Observer pointer" in b for b in docs_check({**docs, "FLOW.md": docs["FLOW.md"].replace("game health", "x")}))
    assert any("שום פעולה" in b for b in docs_check({**docs, "HOWTO.md": docs["HOWTO.md"].replace("אין כאן שום פעולה שלך", "x")}))
    assert any("שום פעולה" in b for b in docs_check({**docs, "HOWTO.md": docs["HOWTO.md"].replace("הדף רק מראה", "no owner step, הדף רק מראה")}))
    import shutil, tempfile                                   # the 'without the game tree' CI pass: oren2/ paths are skipped, not failed
    global ROOT
    real, ROOT = ROOT, Path(tempfile.mkdtemp())
    try:
        for n in ("docs/agents/flow-game-health.md", "docs/design/1069-game-health.md", "tools/game_health_file.py"):
            (ROOT / n).parent.mkdir(parents=True, exist_ok=True); (ROOT / n).write_text("x", encoding="utf-8")
        assert not [b for b in docs_check({n: t + "\n`oren2/ci/screens.js`" for n, t in docs.items()}) if "oren2/" in b]
    finally:
        shutil.rmtree(ROOT); ROOT = real
    assert any("ישן" in b for b in docs_check({**docs, "HOWTO.md": docs["HOWTO.md"].replace("ישן", "x")}))
    assert any("does not exist" in b for b in docs_check({**docs, "docs/agents/flow-game-health.md": docs["docs/agents/flow-game-health.md"].replace("docs/design/1069-game-health.md", "docs/design/nope.md", 1)}))
    assert any("32-hex" in b for b in docs_check({**docs, "docs/agents/flow-game-health.md": docs["docs/agents/flow-game-health.md"] + "\n" + "a0" * 16}))
    assert any("private name" in b for b in docs_check(docs, ["watchdog"]))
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
    bad = check(DOC.read_text(encoding="utf-8"), names) + strict_ok() + docs_check(read_docs(), names)
    if bad:
        print("\n".join("FAIL " + b for b in bad)); sys.exit(1)
    print("ok: game health design holds")
