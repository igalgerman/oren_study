"""#3632: the watchdog ticks that went over their time budget read GitHub live, one call per PR. Inside one loop the open PRs are read ONCE
(the shared snapshot) and each named tick makes at most a fixed number of gh calls, however many PRs are open.
Run: python3 tools/runner/test_watchdog_gh_budget.py"""
import os, sys, json, tempfile, pathlib; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, runner as R, pr_list, conflicts, mergegap

N_PRS = 40
def pr(i):
    return {"number": i, "title": "t", "labels": [], "state": "OPEN", "isDraft": False, "mergeable": "CONFLICTING", "mergeStateStatus": "DIRTY", "autoMergeRequest": None,
            "statusCheckRollup": [], "updatedAt": "2026-12-12T00:00:00Z", "createdAt": "2026-12-12T00:00:00Z", "headRefName": f"lane/{i}", "headRefOid": f"sha{i}",
            "body": f"Fixes #{i}", "commits": [], "comments": [], "files": [{"path": "a.py"}]}
calls = []
def fake_gh(*a, **k):
    calls.append(a)
    if a[:2] == ("pr", "list"): return 0, json.dumps([pr(i) for i in range(1, N_PRS + 1)])
    if a[:2] == ("pr", "view"): return 0, json.dumps({"comments": [], "commits": [], "files": [], "statusCheckRollup": []})
    return 0, "[]"
W.log = lambda *a: None
W._gh_read = fake_gh; R.gh = fake_gh
pr_list._small["until"] = 0.0

def run_loop(*ticks):
    """one loop: snapshot reset, then the ticks; -> number of gh calls"""
    calls.clear(); W._pr_snap_reset(); W._in_tick["on"] = True
    try:
        for t in ticks: t()
    finally: W._in_tick["on"] = False
    return len(calls)

# conflicts_tick + mergegap_tick + the snapshot readers together read the PR list once (no per-PR view calls)
W.resolve_start = lambda a: True; W.tell = lambda *a, **k: None
W.R.repos.GAME = None
def conf(): W.conflicts_tick([])
def gap(): W._mergegap["last"] = 0.0; W.mergegap_tick(now=1e10)
def snap(): W._pl_read("number,comments")
n = run_loop(snap, snap, conf, gap)
pr_lists = [c for c in calls if c[:2] == ("pr", "list")]
views = [c for c in calls if c[:2] == ("pr", "view")]
assert len(pr_lists) == 1 and not views, f"the PR list must be read once per loop with no per-PR view: lists={len(pr_lists)} views={len(views)}"

# fixed cap per tick (any number of PRs): conflicts_tick <= 1 gh call; mergegap_tick <= 3 (the one list + its issue read)
CAPS = {"conflicts_tick": (conf, 1), "mergegap_tick": (gap, 3)}
for name, (fn, cap) in CAPS.items():
    c = run_loop(fn)
    assert c <= cap, f"{name} made {c} gh calls (cap {cap})"
print("OK")
