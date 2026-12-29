"""#1757 batch plan: group small ready P2/P3 pack issues of one area into batch proposals. Run: python3 tools/runner/test_batch_plan.py"""
import os, sys
os.environ["OREN_TEST"] = "1"
import tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-batch-")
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
           I(34, R, title="Batch: Simplicity (#91, #92, #93)"),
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

# ---- #5435: a task listed by ANY open Batch issue (title or list line) is never batched again, whatever the labels
zz = [I(n, R, title=f"W: {n}") for n in range(1, 6)]
for labels in (["blocked"], ["ready-for-agent", "P2"], ["in-progress"], ["needs-orchestrator"], []):
    held = I(100, labels, title="Batch: W (#1)", body="- [ ] #2  b")
    assert B.plan(zz + [dict(held, state="OPEN")])[0]["members"] == [3, 4, 5], labels
    assert B.plan(zz + [held])[0]["members"] == [3, 4, 5], labels                     # no state field = open (main())
assert B.plan(zz + [dict(I(100, [], title="Batch: W (#1)", body="- [ ] #2  b"), state="CLOSED")])[0]["members"] == [1, 2, 3, 4, 5]   # closed batch: free again

# ---- #4917: group by area + sub labels, the stricter "small", the closed blocker, and auto() (the hourly watchdog step)
F = ["ready-for-agent", "P2", "pack", "area:factory", "creator:agent"]
def T(n, sub, extra=(), body="## Acceptance\n- x"): return dict(I(n, F + ["sub:" + sub, *extra], title=f"Thing {n}", body=body), state="OPEN")
lab = [T(1, "merge"), T(2, "merge"), T(3, "merge"), T(4, "lanes"), T(5, "lanes")]
p = B.plan(lab)
assert [x["members"] for x in p] == [[1, 2, 3]] and p[0]["area"] == "factory merge" and {"area:factory", "sub:merge"} <= set(p[0]["labels"]), p
assert "How to work" in p[0]["body"]
for extra in (["effort:high"], ["model:opus"], ["owner-now"], ["owner-order"], ["P1"], ["review"], ["money"]):
    assert B.plan([T(1, "merge"), T(2, "merge"), T(3, "merge", extra)]) == [], extra       # 2 left = no batch
assert B.plan([T(1, "merge"), T(2, "merge"), T(3, "merge", body="## Acceptance\nBlocked by: #99")])[0]["members"] == [1, 2, 3]      # #99 is closed (not in the open list)
assert B.plan([T(1, "merge"), T(2, "merge"), T(3, "merge", body="## Acceptance\nBlocked by: #4"), T(4, "x")]) == []                # #4 still open
assert B.open_prs([{"title": "x", "body": "Closes #7", "headRefName": "lane/8"}]) == {7, 8}

class GH:
    def __init__(self, fail_create=False): self.calls, self.fail = [], fail_create
    def __call__(self, *a, input=None):
        self.calls.append((list(a), input))
        if a[:2] == ("issue", "create"): return (1, "") if self.fail else (0, "https://github.com/o/r/issues/500\n")
        return 0, ""
os.environ["HYGIENE_AUTO_BATCH"] = "on"
g = GH(); made = B.auto(lab, [{"title": "t", "body": "", "headRefName": "lane/4"}], g, log=lambda *_: None)
create = [c for c in g.calls if c[0][:2] == ["issue", "create"]]
assert made == [500] and len(create) == 1, g.calls
args = create[0][0]
assert "creator:groom" in args and "sub:merge" in args and "area:factory" in args and "ready-for-agent" in args and "#1" in create[0][1], args
for n in (1, 2, 3):
    assert any(c[0][:3] == ["issue", "comment", str(n)] and "In batch #500" in " ".join(c[0]) for c in g.calls), n
    assert ["issue", "edit", str(n), "--remove-label", "ready-for-agent"] in [c[0] for c in g.calls], n
g = GH(fail_create=True); assert B.auto(lab, [], g, log=lambda *_: None) == [] and len(g.calls) == 1, g.calls     # a failed create touches no member
g = GH(); assert B.auto(lab[:2] + lab[3:], [], g, log=lambda *_: None) == [] and not g.calls                      # 2 per group = nothing
os.environ["HYGIENE_AUTO_BATCH"] = "off"; g = GH(); assert B.auto(lab, [], g, log=lambda *_: None) == [] and not g.calls   # flag off = nothing
os.environ.pop("HYGIENE_AUTO_BATCH")
import hygiene_flags as HF; assert HF.FLAGS["auto-batch"] == "on"

# the hourly watchdog tick (parked.py) runs it
import json, parked
def tick_gh(*a, input=None):
    tick_gh.calls.append(list(a))
    if a[:2] == ("issue", "list"): return 0, json.dumps([dict(x, labels=[{"name": l} for l in x["labels"]], createdAt="2026-12-20T00:00:00Z", updatedAt="2026-12-20T00:00:00Z") for x in lab])
    if a[:2] == ("pr", "list"): return 0, "[]"
    if a[:2] == ("issue", "create"): return 0, "https://github.com/o/r/issues/600\n"
    return 0, "[]"
tick_gh.calls = []
parked.tick(gh=tick_gh, tell=lambda *_: None, log=lambda *_: None, now=1797746000, questions=lambda: [], st={}, api=lambda *a, **k: [], alarm=lambda *a, **k: None)
assert any(c[:2] == ["issue", "create"] and "Batch: factory merge (#1, #2, #3)" in c for c in tick_gh.calls), tick_gh.calls
print("OK")
