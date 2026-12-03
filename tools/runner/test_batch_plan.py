"""#1757 batch plan: group small ready P2/P3 pack issues of one area into batch proposals. Run: python3 tools/runner/test_batch_plan.py"""
import os, sys
os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import batch_plan as B

def I(n, labels, title="t", body="## Acceptance\n- x"):
    return {"number": n, "title": title, "labels": labels, "body": body}
R = ["ready-for-agent", "P2", "pack"]
issues = [I(n, R, title=f"Simplicity: fix {n}") for n in range(1, 8)]          # 7 simplicity -> one batch
issues += [I(10, R, title="Voice: a"), I(11, R, title="Voice: b")]              # only 2 -> no batch
issues += [I(20, R + ["core"], title="Parent: a")] + [I(n, R, title=f"Parent: {n}") for n in (21, 22, 23)]
issues += [I(30, ["ready-for-agent", "P1", "pack"], title="Simplicity: p1"),     # P1 never
           I(31, R + ["in-progress"], title="Simplicity: busy"),
           I(32, R, title="Simplicity: blocked", body="Blocked by: #31"),
           I(33, R, title="Simplicity: no accept", body="nothing"),
           I(34, R, title="Batch: Simplicity (#1, #2, #3)"),
           I(35, R + ["spec"], title="Simplicity: spec")]
plan = B.plan(issues)
areas = {p["area"]: p for p in plan}
assert set(areas) == {"Simplicity", "Parent"}, areas
assert areas["Simplicity"]["members"] == [1, 2, 3, 4, 5, 6, 7], areas["Simplicity"]   # max 8, none of the excluded
assert areas["Parent"]["members"] == [20, 21, 22, 23] and areas["Parent"]["lane"] == "core"
assert B.plan([I(n, R, title=f"X: {n}") for n in range(1, 20)])[0]["members"] == list(range(1, 9))  # cap 8
assert [p["members"] for p in B.plan([I(n, R, title=f"X: {n}") for n in range(1, 20)])][1] == list(range(9, 17))
assert B.plan([I(1, R + ["core"], title="A: 1")] + [I(n, R, title=f"A: {n}") for n in (2, 3)])[0]["lane"] == "core"
p = areas["Simplicity"]
assert p["title"] == "Batch: Simplicity (#1, #2, #3, #4, #5, #6, #7)" and p["labels"][:3] == ["P2", "ready-for-agent", "pack"], p
assert "Opus medium or higher" in p["body"]
# open PR / blocked-by-others are skipped (same rules as the batch skill)
base = [I(n, R, title=f"Z: {n}") for n in range(1, 6)]
assert B.plan(base)[0]["members"] == [1, 2, 3, 4, 5]
assert B.plan(base, open_pr={1, 2})[0]["members"] == [3, 4, 5]
assert B.plan(base, open_pr={1, 2, 3}) == []
assert B.plan(base + [I(9, R, title="Y: blocker", body="## Acceptance\nBlocked by: #1, #2")])[0]["members"] == [3, 4, 5]
assert B.blocked_targets([I(1, R, body="Blocked by: #7 and #8\nx")]) == {7, 8}
print("OK")
