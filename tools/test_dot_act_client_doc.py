"""#2877: docs/agents/dot-protocol.md states whether the Dot ChatGPT chat can send the authenticated POST /api/dot/act,
with the exact steps or the exact blocker, and names the supported route. Seam: the doc text (the only deliverable).
No key, no secret value, no live call. Run: python3 tools/test_dot_act_client_doc.py"""
import re, sys
from pathlib import Path
doc = (Path(__file__).resolve().parent.parent / "docs" / "agents" / "dot-protocol.md").read_text(encoding="utf-8")
m = re.search(r"^### 5c\..*?(?=^## |^### |\Z)", doc, re.S | re.M)
assert m, "no section 5c (#2877) in dot-protocol.md"
s = m.group(0)
for need, why in [
    ("#2877", "names the issue"),
    ("Verdict", "states the verdict"),
    ("not from the existing Dot chat", "exact blocker for the existing chat"),
    ("OAuth", "blocker of the MCP connector route: OAuth or none only"),
    ("custom GPT", "the one route that can send it"),
    ("API key", "action auth type"),
    ("Bearer", "header form"),
    ("/api/dot/act", "the route"),
    ("operationId", "the schema is given"),
    ("x-openai-isConsequential", "each POST asks the owner"),
    ("one owner to-do", "one to-do, not filed unless the owner wants it"),
    ("one-time code", "supported route named"),
    ("parent_action", "supported route named"),
]:
    assert need in s, f"section 5c lacks '{need}' ({why})"
assert len(re.findall(r"^\d\. ", s, re.M)) <= 3, "owner steps: at most three"
assert not re.search(r"[A-Za-z0-9]{32,}", s), "a long token-like string (no key in docs)"
print("OK dot act client doc")
