"""#3632: the watchdog ticks that went over their time budget read GitHub live, one call per PR. Inside one loop the open PRs are read ONCE
(the shared snapshot) and each named tick makes at most a fixed number of gh calls, however many PRs are open.
Run: python3 tools/runner/test_watchdog_gh_budget.py"""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import testreg   # #5832: no added projects
import os, re, sys, json, tempfile, pathlib; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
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
W.mech_first = lambda a: False   # #5281: no real git here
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
    if c[1:3] == ["issue", "view"]: return 0, json.dumps({"comments": []})      # #4301: the RESULT-line issue read must be answered
    m = c[1] == "api" and re.search(r"/issues/(\d+)$", c[2].split("?")[0])
    if m: return 0, json.dumps({"number": int(m[1]), "state": "open", "title": "t", "body": "", "labels": [], "comments": 0, "user": {"login": "x"}})
    return 0, "[]"
W._gh_read = lambda *a: fake_run(["gh", *a])          # the REST list reader answers like gh
real_run, real_test = R.run, os.environ.pop("OREN_TEST")   # some ticks skip themselves under OREN_TEST (they never make the real read)
R.run = fake_run; R.gh = lambda *a, **k: fake_run(["gh", *a])
W.tell = lambda *a, **k: None; W.alarm = lambda *a, **k: None
LANES = 3       # check_lanes: 3 free lanes (fixed here, not from the PC); it reads the issue list once and checks only the picks (one per free lane)
CHECK_LANES_CAP = 1 + 5 * LANES     # the issue list + per pick: find its PR (2 list reads), the issue + its comments (#4301: that read now succeeds or is refused, never skipped), the open PRs = 16, however many of the 40 issues are ready
def lanes_case():
    gv0, loc0 = R.governor_now, R.local_lanes_now
    g = gv0(); R.governor_now = lambda: {**g, "lanes": LANES, "stop": False}; R.local_lanes_now = lambda *a: LANES
    try: W.check_lanes([])
    finally: R.governor_now, R.local_lanes_now = gv0, loc0
TICKS = {   # name: (call, cap of gh calls per loop)
    "sos_tick": (lambda: (setattr(W, "_sos", {**W._sos, "last": 0.0}), W.sos_tick([], now=1e10)), 3),
    "conflicts_tick": (lambda: W.conflicts_tick([]), 2),      # #5915: + the queued-runs count, read at most once per 5 min (ci_queue.py)
    "review_gap_tick": (lambda: W.review_gap_tick(now=1e10, ts=[], launch=lambda *a, **k: {"ok": True}, seen_path=pathlib.Path(tempfile.mkdtemp()) / "seen.json"), 3),
    "console_views_tick": (W.console_views_tick, 2),
    "mergegap_tick": (gap, 3),
    "todo_tick": (W.todo_tick, 4),
    "ci_gate_tick": (lambda: (W._cig.update(last=0), W.ci_gate_tick()), 6),
    "merge_ok_sweep_tick": (lambda: (W._sweep_last.__setitem__(0, 0), W.merge_ok_sweep_tick()), 2),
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
# #3632 second round: the cases above have PRs with no review, so the per-PR work (owner gate read, merge card, merge attempt, issue labels)
# never ran. These 40 PRs are reviewed + green (half Tier R), and 40 issues are stuck: what scales with the item count is capped per pass.
def pass_pr(i):
    return {**pr(i), "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN", "labels": [{"name": "owner-merge"}] if i % 2 == 0 else [], "headRefOid": "%040x" % i,
            "statusCheckRollup": [{"name": "tests", "status": "COMPLETED", "conclusion": "SUCCESS", "workflowName": "tests"}],
            "commits": [{"committedDate": "2026-12-01T00:00:00Z"}], "files": [{"path": "tools/a.py"}],
            "comments": [{"author": {"login": "igalgerman"}, "createdAt": "2026-12-01T01:00:00Z", "body": "TEST: T0\nVERDICT: PASS"}]}
def stuck_iss(i): return {**iss(i), "labels": [], "updatedAt": "2026-11-01T00:00:00Z", "title": f"t{i}"}
_run0 = fake_run
def fake_run2(cmd, *a, **k):
    c = [str(x) for x in cmd]
    if c[1:3] == ["pr", "list"]: raw.append(" ".join(c[1:4])); return 0, json.dumps([pass_pr(i) for i in range(1, N_PRS + 1)])
    if c[1:3] == ["issue", "list"]: raw.append(" ".join(c[1:4])); return 0, json.dumps([stuck_iss(i) for i in range(101, 141)])    # no open PR names these: all 40 have no live state
    if c[1:3] == ["issue", "view"]: raw.append(" ".join(c[1:4])); return 0, json.dumps({"comments": [], "updatedAt": "2026-12-12T00:00:00Z", "labels": []})
    return _run0(cmd, *a, **k)
def pr_issue_reads(): return [r for r in raw if r.startswith("issue view")]
import owner_q, merge_ok
def real_pass_cases():
    import mergegap, stuck
    gate_reads = []
    owner_q.gate_read = lambda n, *a, **k: (gate_reads.append(n), ([], []))[1]       # the owner-gate read of a Tier R PR (2 GraphQL/REST reads each)
    cases = {}
    def mg(): W._mergegap["last"] = 0.0; W.mergegap_tick(now=1e10)
    cases["mergegap_tick (40 reviewed PRs, 20 Tier R)"] = (mg, 25)
    def sweep(): W._sweep_last[0] = 0; W.merge_ok_sweep_tick()
    cases["merge_ok_sweep_tick (40 reviewed Tier R PRs)"] = (sweep, 12)
    def stk():
        stuck._st.clear(); stuck.STATE.unlink(missing_ok=True)
        owner_q.open_list = lambda: []; W.issues_stuck_tick()
    cases["issues_stuck_tick (40 stuck issues)"] = (stk, 14)
    return cases, gate_reads
try:
    R.run = fake_run2; R.gh = lambda *a, **k: fake_run2(["gh", *a]); W._gh_read = lambda *a: fake_run2(["gh", *a]); os.environ.pop("OREN_TEST", None)
    cases, gate_reads = real_pass_cases()
    for name, (fn, cap) in cases.items():
        raw.clear(); gate_reads.clear(); W._pr_snap_reset(); W._in_tick["on"] = True
        try: fn()
        except Exception as e: print(f"  note: {name} raised {e!r:.100}")
        finally: W._in_tick["on"] = False
        n = len(raw) + 2 * len(gate_reads)
        assert n <= cap, f"{name}: {len(raw)} gh calls + {len(gate_reads)} owner-gate reads (x2) = {n} > cap {cap}: {raw[:12]}"
        print(f"ok {name}: {n} read(s) <= {cap}", raw[:6] if "stuck" in name else "")
finally: R.run = real_run; os.environ["OREN_TEST"] = real_test
# #3632 todo_tick: every open owner to-do item with a done check runs it (a gh/cf call of up to 60 s, 8 side by side): a fixed number per pass, all of them within a few passes.
import owner_todo
def todo_cases():
    checked = []
    items = [{"key": f"k{i}", "check": f"x{i}", "status": "open", "title_he": f"t{i}", "project": "game", "why": {"keep": "secret"}} for i in range(40)]
    owner_todo.CM.conf = lambda: {"read_key": "k"}; owner_todo.fetch = lambda c, kind: items; owner_todo.seed = lambda *a, **k: None
    owner_todo.run_item = lambda it, ctx: checked.append(it["key"]) or False
    owner_todo.merge_ok_batch = lambda *a, **k: None
    owner_todo.STATE = pathlib.Path(tempfile.mkdtemp()) / "todo.json"
    per, seen = [], set()
    for k in range(6):
        checked.clear(); owner_todo.tick(now=1e9 + 3600 * k, send=lambda *a, **k: None, ctx=object(), dot=None, notices=[], unseen="")
        per.append(len(checked)); seen |= set(checked)
    assert max(per) <= 8, f"todo_tick ran {max(per)} done checks in one pass (cap 8): {per}"
    assert seen == {i["key"] for i in items}, f"some to-do checks were never run in 6 passes: {sorted({i['key'] for i in items} - seen)[:5]}"
    print(f"ok todo_tick (40 open to-do items with a check): {per} checks per pass <= 8, all 40 checked within 6 passes")
todo_cases()
# #3632 ci_gate_tick: a fixed 4 reads in a row; live they each waited their 60 s timeout. The worst case (all four time out) must stay under the tick's 120 s.
tmo = []
_r = R.run
R.run = lambda cmd, *a, **k: (tmo.append(k.get("timeout") or 0), _r(cmd, *a, **k))[1]
try:
    R.run = lambda cmd, *a, **k: (tmo.append(k.get("timeout") or 0), fake_run(cmd, *a, **k))[1]
    os.environ.pop("OREN_TEST", None); raw.clear(); W._pr_snap_reset(); W._in_tick["on"] = True; W._cig.update(last=0)
    try: W.ci_gate_tick()
    finally: W._in_tick["on"] = False
finally: R.run = _r
assert tmo and sum(tmo) <= 100, f"ci_gate_tick: its gh reads may wait {sum(tmo)} s in total (timeouts {tmo}), limit 100 s"
print(f"ok ci_gate_tick: {len(tmo)} reads, worst case {sum(tmo)} s <= 100 s")
# fairness: the Tier R PRs over the per-pass limit are not starved; every one of the 20 is looked at (its owner gate read) within 7 passes
R.run = fake_run2; R.gh = lambda *a, **k: fake_run2(["gh", *a]); W._gh_read = lambda *a: fake_run2(["gh", *a]); os.environ.pop("OREN_TEST", None)
seen_prs = set(); owner_q.gate_read = lambda n, *a, **k: (seen_prs.add(n), ([], []))[1]
(R.RUNS / "mergegap.json").unlink(missing_ok=True)
for k in range(7):
    W._pr_snap_reset(); W._in_tick["on"] = True; W._mergegap["last"] = 0.0
    try: W.mergegap_tick(now=1e10 + 400 * k)
    finally: W._in_tick["on"] = False
assert len(seen_prs) == 20, f"mergegap_tick starves Tier R PRs: only {len(seen_prs)} of 20 were looked at in 7 passes"
print("ok mergegap_tick: all 20 Tier R PRs looked at within 7 passes")
R.run = real_run; os.environ["OREN_TEST"] = real_test
# #3632 sos_tick: besides gh it ran `git ls-remote` + `git fetch` (60 s each, network) on EVERY pass. Now the branch heads are kept 5 min and the git network calls end at 20 s.
git_calls = []
def fake_git(args, timeout=60):
    git_calls.append((args[0], timeout))
    if args[0] == "ls-remote": return 0, "%040x\trefs/heads/lane/7\n" % 7
    if args[0] == "cat-file": return 1, ""
    return 0, ""
_g0 = R.remote.git_run; R.remote.git_run = fake_git
R.run = fake_run2; R.gh = lambda *a, **k: fake_run2(["gh", *a]); W._gh_read = lambda *a: fake_run2(["gh", *a]); os.environ.pop("OREN_TEST", None)
try:
    W._sos_git.update(at=0.0, heads=None)
    for k in range(3):       # three passes inside the 5 min
        W._pr_snap_reset(); W._in_tick["on"] = True
        try: W._bulk_refuse([iss(i) for i in range(1, 41)])      # the part of sos_tick that reads branches (sos_tick itself stops early with no lane view)
        except Exception as e: print(f"  note: sos_tick raised {e!r:.100}")
        finally: W._in_tick["on"] = False
    net = [c for c in git_calls if c[0] in ("ls-remote", "fetch")]
    assert len([c for c in net if c[0] == "ls-remote"]) <= 1 and len([c for c in net if c[0] == "fetch"]) <= 1, f"sos_tick: git network calls in 3 passes: {net}"
    assert net and all(t <= 20 for _, t in net), f"sos_tick: a git network call may wait over 20 s: {net}"
    print(f"ok sos_tick: {len(net)} git network call(s) in 3 passes, each <= 20 s")
    # #3912: a FAILED ls-remote is not cached: the next pass asks again (one slow GitHub moment must not blind the alarm for 5 min)
    fail = {"on": True}; git_calls.clear()
    def fake_git_fail(args, timeout=60):
        if args[0] == "ls-remote" and fail["on"]: git_calls.append(("ls-remote", timeout)); return 1, "timeout"
        return fake_git(args, timeout)
    R.remote.git_run = fake_git_fail; W._sos_git.update(at=0.0, heads=None)
    for on in (True, False):
        fail["on"] = on; W._pr_snap_reset(); W._in_tick["on"] = True
        try: W._bulk_refuse([iss(1)])
        except Exception as e: print(f"  note: raised {e!r:.100}")
        finally: W._in_tick["on"] = False
    assert len([c for c in git_calls if c[0] == "ls-remote"]) == 2 and W._sos_git["heads"], f"failed ls-remote was cached: {git_calls}"
    print("ok sos_tick: a failed ls-remote is retried on the next pass")
finally: R.remote.git_run = _g0; R.run = real_run; os.environ["OREN_TEST"] = real_test
print("OK")
