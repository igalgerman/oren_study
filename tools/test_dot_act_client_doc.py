"""#2877: docs/agents/dot-protocol.md states whether the Dot ChatGPT chat can send the authenticated POST /api/dot/act,
with the exact blocker (the verdict is: cannot), real custom GPT dates, and names the supported route. Seam: the doc text (the only deliverable).
No key, no secret value, no live call. Run: python3 tools/test_dot_act_client_doc.py"""
import re, sys
from pathlib import Path
doc = (Path(__file__).resolve().parent.parent / "docs" / "agents" / "dot-protocol.md").read_text(encoding="utf-8")
m = re.search(r"^### 5c\..*?(?=^## |^### |\Z)", doc, re.S | re.M)
assert m, "no section 5c (#2877) in dot-protocol.md"
s = m.group(0)
for need, why in [
    ("#2877", "names the issue"),
    ("Verdict: cannot", "states the verdict: cannot"),
    ("existing Dot chat", "exact blocker for the existing chat"),
    ("OAuth", "blocker of the connector / MCP route: OAuth or none only"),
    ("Bearer", "the key form the route needs"),
    ("11 Dec 2026", "real retirement date of custom GPTs"),
    ("26 Oct 2026", "end of new custom GPT creation (Enterprise)"),
    ("Feb 2027", "deferral"),
    ("/api/dot/act", "the route"),
    ("one-time code", "supported route named"),
    ("parent_action", "supported route named"),
]:
    assert need in s, f"section 5c lacks '{need}' ({why})"
for gone in ("Verdict: not from", "yes from a separate custom GPT", "later in 2026 and 2027", "operationId", "paste it in the GPT"):
    assert gone not in s, f"section 5c still holds the old text '{gone}'"
assert not re.search(r"^\d\. ", s, re.M), "no owner steps are kept (they cannot be followed)"
assert not re.search(r"[A-Za-z0-9]{32,}", s), "a long token-like string (no key in docs)"
print("OK dot act client doc")
