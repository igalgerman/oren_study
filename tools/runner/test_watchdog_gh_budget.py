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

# #3632 Acceptance 2: EVERY tick named in the issue makes at most a fixed number of gh calls per loop, with 40 PRs and 40 issues open.
# All gh calls end in runner.run (cmd[0] == "gh"), so that is counted; the tick runs inside a loop (_in_tick) with a fresh snapshot.
def iss(i): return {"number": i, "title": "t", "labels": [{"name": "ready-for-agent"}, {"name": "game"}], "createdAt": "2026-12-01T00:00:00Z", "updatedAt": "2026-12-01T00:00:00Z", "body": "## Acceptance\n- one point (test_x.py)", "author": {"login": "x"}, "comments": [], "state": "OPEN"}
raw = []
def fake_run(cmd, *a, **k):
    c = [str(x) for x in cmd]
    if c[:1] != ["gh"]: return 0, "[]"
    raw.append(" ".join(c[1:4]))
    if c[1:3] == ["pr", "list"]: return 0, json.dumps([pr(i) for i in range(1, N_PRS + 1)])
    if c[1:3] == ["pr", "view"]: return 0, json.dumps({"comments": [], "commits": [], "files": [], "statusCheckRollup": []})
    if c[1:3] == ["issue", "list"]: return 0, json.dumps([iss(i) for i in range(1, 41)])
    return 0, "[]"
W._gh_read = lambda *a: fake_run(["gh", *a])          # the REST list reader answers like gh
real_run, real_test = R.run, os.environ.pop("OREN_TEST")   # some ticks skip themselves under OREN_TEST (they never make the real read)
R.run = fake_run; R.gh = lambda *a, **k: fake_run(["gh", *a])
W.tell = lambda *a, **k: None; W.alarm = lambda *a, **k: None
LANES = 3       # check_lanes: 3 free lanes (fixed here, not from the PC); it reads the issue list once and checks only the picks (one per free lane)
CHECK_LANES_CAP = 1 + 4 * LANES     # the issue list + per pick: find its PR (2 list reads), the issue, the open PRs = 13, however many of the 40 issues are ready
def lanes_case():
    gv0, loc0 = R.governor_now, R.local_lanes_now
    g = gv0(); R.governor_now = lambda: {**g, "lanes": LANES, "stop": False}; R.local_lanes_now = lambda *a: LANES
    try: W.check_lanes([])
    finally: R.governor_now, R.local_lanes_now = gv0, loc0
TICKS = {   # name: (call, cap of gh calls per loop)
    "sos_tick": (lambda: (setattr(W, "_sos", {**W._sos, "last": 0.0}), W.sos_tick([], now=1e10)), 3),
    "conflicts_tick": (lambda: W.conflicts_tick([]), 1),
    "review_gap_tick": (lambda: W.review_gap_tick(now=1e10, ts=[], launch=lambda *a, **k: {"ok": True}, seen_path=pathlib.Path(tempfile.mkdtemp()) / "seen.json"), 3),
    "console_views_tick": (W.console_views_tick, 2),
    "mergegap_tick": (gap, 3),
    "todo_tick": (W.todo_tick, 4),
    "ci_gate_tick": (lambda: (W._cig.update(last=0), W.ci_gate_tick()), 6),
    "merge_ok_sweep_tick": (lambda: (W._sweep_last.__setitem__(0, 0), W.merge_ok_sweep_tick()), 1),
    "issues_stuck_tick": (W.issues_stuck_tick, 6),
    "check_lanes": (lanes_case, CHECK_LANES_CAP),
}
try:
    for name, (fn, cap) in TICKS.items():
        raw.clear(); W._pr_snap_reset(); W._in_tick["on"] = True
        try: fn()
        except Exception as e: print(f"  note: {name} raised {e!r:.100} after {len(raw)} gh call(s)")
        finally: W._in_tick["on"] = False
        assert len(raw) <= cap, f"{name} made {len(raw)} gh calls (cap {cap}): {raw}"
        assert name != "check_lanes" or len(raw) == CHECK_LANES_CAP, f"check_lanes did not reach its per-pick reads (an early return tests nothing): {raw}"
        print(f"ok {name}: {len(raw)} gh call(s) <= {cap}")
finally: R.run = real_run; os.environ["OREN_TEST"] = real_test
print("OK")
