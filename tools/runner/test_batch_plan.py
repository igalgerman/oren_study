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
issues = [I(n, R, title=f"Simplicity: fix {n}") for n in range(1, 8)]          # 7 simplicity -> 3 + 3, one stays alone
issues += [I(10, R, title="Voice: a")]                                          # only 1 -> no batch
issues += [I(20, R + ["core"], title="Parent: a")] + [I(n, R, title=f"Parent: {n}") for n in (21, 22, 23)]
issues += [I(30, ["ready-for-agent", "P1", "pack"], title="Simplicity: p1"),     # P1 never
           I(31, R + ["in-progress"], title="Simplicity: busy"),
           I(32, R, title="Simplicity: blocked", body="Blocked by: #31"),
           I(33, R, title="Simplicity: no accept", body="nothing"),
           I(34, R, title="Batch: Simplicity (#91, #92, #93)"),
           I(35, R + ["spec"], title="Simplicity: spec")]
plan = B.plan(issues)
areas = {}
for p in plan: areas.setdefault(p["area"], p)
assert set(areas) == {"Simplicity", "Parent"}, areas
assert areas["Simplicity"]["members"] == [1, 2, 3], areas["Simplicity"]   # 50 lines each without a Size line, 150 at most; none of the excluded
assert [p["members"] for p in plan if p["area"] == "Simplicity"] == [[1, 2, 3], [4, 5, 6]], plan
assert areas["Parent"]["members"] == [21, 22, 23] and areas["Parent"]["lane"] == "pack"   # core stays alone (#6814)
F = ["ready-for-agent", "P2", "pack", "area:factory", "creator:agent"]
def T(n, sub, extra=(), body="## Acceptance\n- x"): return dict(I(n, F + ["sub:" + sub, *extra], title=f"Thing {n}", body=body), state="OPEN")
def S(n, lines, **k): return I(n, R, body=f"## Acceptance\n- x\n\nSize: ~{lines} lines\n", **{"title": f"X: {n}", **k})
def M(items): return [p["members"] for p in B.plan(items)]
assert M([S(n, 10) for n in range(1, 13)]) == [[1, 2, 3, 4, 5], [6, 7, 8, 9, 10], [11, 12]]        # at most 5 members, whatever their size
assert M([S(1, 100), S(2, 100), S(3, 50), S(4, 40)]) == [[1, 3], [2, 4]]                          # first fit up to 150 lines
assert M([S(1, 151), S(2, 20), S(3, 30)]) == [[2, 3]] and M([S(1, 150), S(2, 20)]) == []         # a big one stays alone; nobody waits for company
assert "Size: ~50 lines" in B.plan([S(2, 20), S(3, 30)])[0]["body"] and "own commit" in B.plan([S(2, 20), S(3, 30)])[0]["body"]
for extra in ("core", "express", "P0", "showstopper"): assert M([S(1, 10), dict(S(2, 10), labels=R + [extra])]) == [], extra
for f in ("tools/runner/merge.py", "tools/runner/approver.py", "tools/runner/new_gate.py", "tools/guard/guard.py", ".claude/settings.json", "tools/backup_restore.py", "tools/name_guard.py"):
    x = S(2, 10); x["body"] += f"Files: {f}\n"; assert B.alone(x) and M([S(1, 10), x]) == [], f
x = S(2, 10); x["body"] += "Files: tools/runner/board.py\n"; assert M([S(1, 10), x]) == [[1, 2]]
for t, f in (("Backup alarm repeats twice", ""), ("Merge retry when the head moved", ""), ("The runner merges a PR twice", ""), ("Squash merge picks the wrong head", ""), ("guard.py refuses a safe command", ""), ("The guard blocks a safe read", "Files: guard.py\n"), ("Merge queue: retry merge when head moved", ""), ("Auto-merge gate: clearer text", "Files: tools/runner/mechsync.py\n")):
    x = dict(T(2, "desks"), title=t); x["body"] += "\n" + f; assert B.alone(x) and B.plan([T(1, "desks"), x]) == [], t      # review of #6856
assert B.alone(T(1, "merge")) and not B.alone(dict(T(1, "desks"), title="Board: the row after a merge shows the wrong hour"))
assert B.has_room("", 4) and not B.has_room("", 5) and B.has_room("Size: ~50 lines", 2, [50, 50]) and not B.has_room("Size: ~51 lines", 2, [50, 50]) and not B.has_room("Size: ~100 lines", 2, [140]) and "Size: ~90 lines" in B.grown("Size: ~80 lines", 10) and "Size: ~130 lines" in B.grown("x\nSize: ~80 lines\n")
assert B.oversize([S(1, 151), S(2, 150), dict(S(3, 400), labels=["later"]), I(4, R, body="Size: ~300 lines\nCannot split: one schema change"), I(5, R)]) == [(1, 151)]
p = areas["Simplicity"]
assert p["title"] == "Batch: Simplicity (#1, #2, #3)" and p["labels"][:3] == ["P2", "ready-for-agent", "pack"], p
assert "Opus medium or higher" in p["body"]
# open PR / blocked-by-others are skipped (same rules as the batch skill)
base = [I(n, R, title=f"Z: {n}") for n in range(1, 6)]
assert B.plan(base)[0]["members"] == [1, 2, 3]
assert B.plan(base, open_pr={1, 2})[0]["members"] == [3, 4, 5]
assert B.plan(base, open_pr={1, 2, 3, 4}) == []
assert B.plan(base + [I(9, R, title="Y: blocker", body="## Acceptance\nBlocked by: #1, #2")])[0]["members"] == [3, 4, 5]
assert B.blocked_targets([I(1, R, body="Blocked by: #7 and #8\nx")]) == {7, 8}

# ---- #5435: a task listed by ANY open Batch issue (title or list line) is never batched again, whatever the labels
zz = [I(n, R, title=f"W: {n}") for n in range(1, 6)]
for labels in (["blocked"], ["ready-for-agent", "P2"], ["in-progress"], ["needs-orchestrator"], []):
    held = I(100, labels, title="Batch: W (#1)", body="- [ ] #2  b")
    assert B.plan(zz + [dict(held, state="OPEN")])[0]["members"] == [3, 4, 5], labels
    assert B.plan(zz + [held])[0]["members"] == [3, 4, 5], labels                     # no state field = open (main())
assert B.plan(zz + [dict(I(100, [], title="Batch: W (#1)", body="- [ ] #2  b"), state="CLOSED")])[0]["members"] == [1, 2, 3]   # closed batch: free again

# ---- #4917: group by area + sub labels, the stricter "small", the closed blocker, and auto() (the hourly watchdog step)
lab = [T(1, "desks"), T(2, "desks"), T(3, "desks"), T(4, "lanes"), T(5, "lanes")]
p = B.plan(lab)
assert [x["members"] for x in p] == [[1, 2, 3], [4, 5]] and p[0]["area"] == "factory desks" and {"area:factory", "sub:desks"} <= set(p[0]["labels"]), p
assert "How to work" in p[0]["body"]
for extra in (["effort:high"], ["model:opus"], ["owner-now"], ["owner-order"], ["P1"], ["review"], ["money"]):
    assert B.plan([T(1, "desks"), T(3, "desks", extra)]) == [], extra       # 1 left = no batch
assert B.plan([T(1, "desks"), T(2, "desks"), T(3, "desks", body="## Acceptance\nBlocked by: #99")])[0]["members"] == [1, 2, 3]      # #99 is closed (not in the open list)
assert B.plan([T(1, "desks"), T(3, "desks", body="## Acceptance\nBlocked by: #4"), T(4, "x")]) == []                # #4 still open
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
assert made == [500] and len(create) == 1, g.calls   # #4 has an open PR, so #5 is left alone
args = create[0][0]
assert "creator:groom" in args and "sub:desks" in args and "area:factory" in args and "ready-for-agent" in args and "#1" in create[0][1], args
for n in (1, 2, 3):
    assert any(c[0][:3] == ["issue", "comment", str(n)] and "In batch #500" in " ".join(c[0]) for c in g.calls), n
    assert ["issue", "edit", str(n), "--remove-label", "ready-for-agent"] in [c[0] for c in g.calls], n
g = GH(fail_create=True); assert B.auto(lab, [], g, log=lambda *_: None) == [] and len(g.calls) == 2, g.calls     # a failed create touches no member
g = GH(); assert B.auto(lab[2:4], [], g, log=lambda *_: None) == [] and not g.calls                      # 1 per group = nothing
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
assert any(c[:2] == ["issue", "create"] and "Batch: factory desks (#1, #2, #3)" in c for c in tick_gh.calls), tick_gh.calls

# #6814: every 10 minutes, and a cached list that does not show the new batch yet files no second one
st, t0 = {}, 1797746000
def bt(at): tick_gh.calls.clear(); return parked.batch_tick(gh=tick_gh, log=lambda *_: None, now=at, st=st)
assert bt(t0) and sum(c[:2] == ["issue", "create"] for c in tick_gh.calls) == 2, tick_gh.calls     # merge and lanes
assert bt(t0 + 599) is None and not tick_gh.calls
assert bt(t0 + 600) == [] and not any(c[:2] == ["issue", "create"] for c in tick_gh.calls), tick_gh.calls
assert bt(t0 + 3601), "after an hour a member that is ready again may be batched"
parked.BATCH_FILE.unlink(missing_ok=True); parked._st.clear()                                      # the state is on disk: a watchdog restart files nothing twice
tick_gh.calls.clear(); assert parked.batch_tick(gh=tick_gh, log=lambda *_: None, now=t0); parked._st.clear()
tick_gh.calls.clear(); assert parked.batch_tick(gh=tick_gh, log=lambda *_: None, now=t0 + 60) is None and not tick_gh.calls
parked._st.clear(); assert parked.batch_tick(gh=tick_gh, log=lambda *_: None, now=t0 + 700) == []
parked.BATCH_FILE.write_text("[broken"); parked._st.clear(); assert parked.batch_tick(gh=tick_gh, log=lambda *_: None, now=t0 + 800)
# the hourly tick names a task above the limit, and holds nothing
al = []; lab.append(T(9, "big", body="## Acceptance\n- x\nSize: ~400 lines")); tick_gh.calls.clear()
parked.tick(gh=tick_gh, tell=lambda *_: None, log=lambda *_: None, now=t0, questions=lambda: [], st={}, api=lambda *a, **k: [], alarm=lambda *a, **k: al.append((a, k)))
assert [a[1] for a, k in al] == ["size#9"] and "~400 lines" in al[0][0][2] and not any(c[2:3] == ["9"] for c in tick_gh.calls), (al, tick_gh.calls)
print("OK")
