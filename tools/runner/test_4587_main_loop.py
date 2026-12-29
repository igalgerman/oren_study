"""#4587 (round 7): the steps the 24 Dec logs named. orphan_tick read every open PR's heavy fields to find the one PR of a runless issue, and that issue's comments again;
a loop longer than the 300 s reuse re-read unchanged PRs inside the same pass; disk_tick walked the worktrees with no time bound.
Run: python3 tools/runner/test_4587_main_loop.py"""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import testreg   # #5832: no added projects
import json, os, sys, tempfile, time
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, watchdog as W, ghcache, pr_list as PL, diskwatch as D

NOW = time.time(); ISO = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 3600))
R.repos.GAME = None

# ---------- 1. orphan_tick: only the runless issue's own PR is read; its comments come from the snapshot ----------
def pr(n): return {"number": n, "title": "t", "labels": [], "state": "OPEN", "isDraft": False, "mergeable": "CONFLICTING", "mergeStateStatus": "DIRTY", "updatedAt": ISO, "createdAt": ISO,
                   "headRefName": f"lane/{n}", "headRefOid": f"sha{n}", "body": f"Fixes #{n}", "commits": [{"committedDate": ISO}], "comments": []}
prs = [pr(n) for n in range(700, 730)] + [pr(601)]
issue = {"number": 601, "title": "t", "labels": [{"name": "in-progress"}], "createdAt": ISO, "comments": []}
ghcache._save({"ts": NOW, "open": [issue], "open_complete": True, "closed": [], "closed_total": 0, "prs": prs, "prs_complete": True, "open_prs": len(prs)})
(R.RUNS / "601").mkdir(parents=True, exist_ok=True); (R.RUNS / "601" / "where").write_text("remote")
reads = []
def fake_run(cmd, *a, **k):
    c = [str(x) for x in cmd]
    if c[:1] != ["gh"]: return 1, ""
    reads.append(" ".join(c[1:]))
    if c[1:3] == ["pr", "list"]: return 0, json.dumps([{**x, "statusCheckRollup": [], "files": [], "autoMergeRequest": None} for x in prs])
    if c[1:3] == ["pr", "view"]: return 0, json.dumps({**pr(int(c[3])), "statusCheckRollup": []})
    if c[1] == "api":
        path = c[2].split("?")[0]
        if path.endswith("/pulls/601"): return 0, json.dumps({"number": 601, "state": "open", "draft": False, "head": {"sha": "sha601", "ref": "lane/601"}, "base": {"ref": "main"}, "mergeable": False, "body": "Fixes #601"})
        if "/check-runs" in path: return 0, json.dumps({"total_count": 0, "check_runs": []})
        if path.endswith("/status"): return 0, json.dumps({"statuses": []})
        return 0, "[]"
    return 1, "refused (test)"
R.run = fake_run
R.gh = lambda *a, **k: fake_run(["gh", *a])
W._pr_snap_reset(); W._in_tick["on"] = True; W._orphan["last"] = 0
W.orphan_tick([])
W._in_tick["on"] = False; W._pass_drop()
seen = json.loads((R.RUNS / "orphans_seen.json").read_text(encoding="utf-8"))
assert "601" in seen, ("the orphan is still found", seen, reads)
others = [r for r in reads if any(f"/{n}" in r or f"view {n} " in r for n in range(700, 730))]
assert not [r for r in reads if r.startswith("pr list") and "comments" in r], ("no list of every open PR with its heavy fields", reads)
assert not others, (f"{len(others)} reads of PRs that no runless issue has", others[:5])
assert not [r for r in reads if "issues/601/comments" in r and reads.count(r) > 1], reads
assert not [r for r in reads if r.startswith("issue view 601")], ("the issue's comments are in the snapshot", reads)
print("ok #4587 orphan_tick reads one PR, not all")

# ---------- 2. pr_list: an unchanged PR is read once per pass, however long the pass is ----------
views = []
def hub(*a):
    if a[:2] == ("pr", "list"):
        if "comments" in a[-1]: return 1, "exceeds the node limit"
        return 0, json.dumps([{"number": 1, "updatedAt": "u1", "headRefOid": "h1", "mergeStateStatus": "CLEAN"}])
    views.append(a[2]); return 0, json.dumps({"comments": [], "commits": [], "files": [], "statusCheckRollup": []})
def read(now): return PL.read(hub, "number,comments", now=now, reuse_s=300)
PL._heavy.clear(); PL._small["until"] = 0.0
PL.new_pass(1000); read(1000); read(1000 + 500)
assert views == ["1"], ("re-read inside one pass", views)
PL.new_pass(1600); read(1600)
assert views == ["1", "1"], ("a new pass reads an entry older than reuse_s again", views)
PL.new_pass(1700); read(1700)
assert views == ["1", "1"], ("a young entry is still reused across passes", views)
read(1700 + PL.WAITED_REUSE_S)
assert len(views) == 3, ("a stuck main loop never keeps an entry for ever", views)
started = []; real = PL.new_pass; PL.new_pass = lambda now=None: started.append(1)
W._pr_snap_reset(); PL.new_pass = real
assert started == [1], "every watchdog pass tells pr_list it started"
print("ok #4587 one heavy read per unchanged PR per pass")

# ---------- 3. disk_tick: the walk for the top consumers is bounded ----------
big = tempfile.mkdtemp(prefix="disk-test-")
for i in range(20):
    os.makedirs(os.path.join(big, "wt-1", f"d{i}")); open(os.path.join(big, "wt-1", f"d{i}", "f"), "w").write("x" * 100)
os.makedirs(os.path.join(big, "wt-2")); open(os.path.join(big, "wt-2", "f"), "w").write("x")
ticks = iter(range(10000))
rows = D.top_consumers([big], clock=lambda: next(ticks), budget_s=3)
assert len(rows) == 2 and any(" over " in r for r in rows), ("a cut walk still names what it saw, as a lower bound", rows)
assert not any(" over " in r for r in D.top_consumers([big])), "a small tree is measured whole"
print("ok #4587 disk_tick walk bounded")
