"""#4855 (#4788 step 4): start-time model label lint. Run: python3 tools/runner/test_label_lint.py"""
import os; os.environ["OREN_TEST"] = "1"
import sys; from pathlib import Path; sys.path.insert(0, str(Path(__file__).resolve().parent))
import label_lint as L

F = ["pack", "P2", "model:opus", "effort:high", "area:factory"]
assert L.start_pick(F, "Codex worker: start it as the separate Windows user (launcher and file hand-off)")[:2] == ("sonnet", "medium")
assert L.start_pick(["model:opus", "area:console"], "Console timeline: replace its local project row with the page-wide switcher")[:2] == ("sonnet", "medium")
assert "#4788" in L.start_pick(F, "x")[2]
# the owner's order always wins
for o in ("owner-order", "owner-worker", "creator:owner"): assert L.start_pick(F + [o], "Codex worker") is None, o
# an Opus row of the table in the title keeps Opus
for t in ("Runner: merge lock race", "Governor shift", "Private project registry with a name guard", "Save/sync of the kid profile", "Audit of usage"):
    assert L.start_pick(F, t) is None, t
# Fable is never touched; other areas, sonnet labels and no label: unchanged
assert L.start_pick(F + ["model:fable"], "x") is None
assert L.start_pick(["model:opus", "area:game"], "x") is None and L.start_pick(["model:sonnet", "area:factory"], "x") is None and L.start_pick([], "x") is None
print("test_label_lint ok")
