"""#3337: the inbox evidence rule for new factory issues. Run: python3 tools/test_evidence_rule.py"""
import re, pathlib
R = pathlib.Path(__file__).resolve().parent.parent
doc = (R / "docs/agents/triage-labels.md").read_text(encoding="utf-8")
m = re.search(r"^## Evidence rule for new factory issues.*?\n(.*?)(?=^## |\Z)", doc, re.S | re.M)
assert m, "section 'Evidence rule for new factory issues' missing in docs/agents/triage-labels.md"
body = [l for l in m.group(1).splitlines() if l.strip()]
assert 1 <= len(body) <= 6, f"rule must be at most 6 lines, is {len(body)}"
text = " ".join(body).lower()
for w in ("incident", "alarm", "scoreboard", "`later`", "one line"):
    assert w in text, f"rule must mention {w!r}"
for w in ("p0", "main-red", "security", "privacy", "owner-order"):   # exempt, never held
    assert w in text, f"exemption {w!r} missing"
assert "## evidence rule for new factory issues" not in (R / "CLAUDE.md").read_text(encoding="utf-8").lower(), "rule must not live in CLAUDE.md"
assert "`core`/`game`" in text, "rule must say how factory is told from game"
print("ok")
