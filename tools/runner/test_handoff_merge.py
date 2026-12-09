"""#3064: a nightly handoff PR (branch nightly/handoff-<date>, ONLY ORCHESTRATOR.md, changes only inside '## Handoff (nightly)')
needs no Opus approver start; any other change to ORCHESTRATOR.md or any other file does."""
import os, sys
os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import merge_rules as M

OK = "@@ -48,4 +48,2 @@ x\n \n ## Handoff (nightly)\n-old line\n+new line\n"
F = [{"path": "ORCHESTRATOR.md"}]
B = "nightly/handoff-2026-12-08"
assert M.handoff_only(F, B, {"ORCHESTRATOR.md": OK})
assert not M.handoff_only(F, "lane/5", {"ORCHESTRATOR.md": OK}), "wrong branch"
assert not M.handoff_only(F + [{"path": "FLOW.md"}], B, {"ORCHESTRATOR.md": OK}), "other file"
assert not M.handoff_only([{"path": "FLOW.md"}], B, {"FLOW.md": OK}), "other file only"
assert not M.handoff_only([{"path": "ORCHESTRATOR.md", "previous": "X.md"}], B, {"ORCHESTRATOR.md": OK}), "rename"
assert not M.handoff_only(F, B, {"ORCHESTRATOR.md": "@@ -5,3 +5,3 @@\n a\n-b\n+c\n ## Handoff (nightly)\n"}), "change before the heading"
assert not M.handoff_only(F, B, {"ORCHESTRATOR.md": OK + "+## New rule\n"}), "new heading"
assert not M.handoff_only(F, B, {}), "no patch"
assert not M.handoff_only(None, B, {"ORCHESTRATOR.md": OK}), "unreadable"
print("ok")
