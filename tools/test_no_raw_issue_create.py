#!/usr/bin/env python3
"""#3600: the rule "sessions do not use raw `gh issue create -R ...`; file through tools/file.py" (was prose in CLAUDE.md) is a lint now.
No rule file, role doc, skill or runner prompt may tell a session to run `gh issue create` with -R / --repo (that skips the duplicate check, the registry
choice of the repo and the standard labels of tools/file.py, #956). A line that FORBIDS it (never / not / no / refuses / deny / block) is fine.
Fails with the file:line list. The self-test feeds the same check a bad line. Run: python3 tools/test_no_raw_issue_create.py"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = re.compile(r"gh\s+issue\s+create\b[^\n]*?(?:\s-R\b|\s--repo\b)")
FORBIDS = re.compile(r"\b(never|not|no|refuses?|den(?:y|ies)|blocks?|don't|without)\b", re.I)
SKIP = {Path(__file__).resolve()}

def offenders(texts):
    """texts: {name: text} -> ['name:line text'] for each line that runs raw `gh issue create -R` without forbidding it."""
    out = []
    for name, t in texts.items():
        for n, line in enumerate(t.splitlines(), 1):
            if RAW.search(line) and not FORBIDS.search(line): out.append(f"{name}:{n} {line.strip()[:100]}")
    return out

def files():
    got = [p for p in ROOT.glob("*.md")] + [p for d in ("docs", ".claude", "tools") for p in (ROOT / d).rglob("*") if p.suffix in (".md", ".py", ".toml", ".json", ".yml")]
    return sorted(p for p in got if p.is_file() and p.resolve() not in SKIP and "__pycache__" not in p.parts and ".runs" not in p.parts)

if __name__ == "__main__":
    texts = {p.relative_to(ROOT).as_posix(): p.read_text(encoding="utf-8", errors="replace") for p in files()}
    assert len(texts) > 50, "rule files not found"
    bad = offenders(texts)
    assert not bad, "a rule file or prompt tells sessions to run raw `gh issue create -R` (use python3 tools/file.py issue, #3600):\n" + "\n".join(bad)
    # self-test: bad lines are found, forbidding lines and other commands are not
    assert offenders({"x.md": "Run `gh issue create -R igalgerman/x --title t`"}) == ["x.md:1 Run `gh issue create -R igalgerman/x --title t`"]
    assert len(offenders({"x.py": "cmd = f\"gh issue create --repo {REPO} --title t\""})) == 1
    assert offenders({"x.md": "Never raw `gh issue create -R`."}) == []
    assert offenders({"x.md": "gh issue create --title t\ngh pr create --repo a/b\ngh issue comment 5 -R a/b"}) == []
    print("ok #3600 no raw gh issue create -R in", len(texts), "rule files")
