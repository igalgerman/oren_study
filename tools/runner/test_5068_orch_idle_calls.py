"""#5068: the watchdog step orch_idle_tick made one gh call per open PR several times over (a refused heavy PR list = one `gh pr view` per PR on every run, one `gh issue view` per issue
of every PASSed PR, one `gh pr view --json comments` per approver-marked PR): 68-83 calls, 100-120 s, the step was abandoned at its 120 s limit three runs in a row.
Now the PR list is the loop's snapshot (or the 90 s reuse), the issue labels come from the ONE open-issue list, the approver's comments from the snapshot.
This test counts the gh calls with a fake gh and fails when the count grows with the number of PRs. It sends nothing (alarm, tell, hc are fakes).
Run: python3 tools/runner/test_5068_orch_idle_calls.py"""
import os, tempfile, sys, json, threading
os.environ["RUNNER_RUNS"] = RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.argv.append("--dry-run")
import runner as R, watchdog as W, pr_list, review_log as RL

NOW = 1_800_000_000.0
OLD = "2026-11-26T09:00:00Z"
GREEN = [{"conclusion": "SUCCESS"}]
W.NUDGED_HEADS = Path(tempfile.mkdtemp()) / "nh.json"
W.locked_issues = lambda: set()
W.OQ.open_list = lambda gh=None: []
W.R.hc_json = lambda *a, **k: {"state": "live", "status": "done"}
nudges = []
W.alarm = lambda rule, subj, text, info=False: nudges.append(text)
W.log = lambda *a, **k: None

def make_prs(n):
    out = []
    for i in range(n):
        pr, issue, sha = 1000 + i, 200 + i, f"{i + 1:040x}"
        out.append(dict(number=pr, title="t", isDraft=False, labels=[], state="OPEN", autoMergeRequest=None, statusCheckRollup=GREEN, updatedAt=OLD, createdAt=OLD,
                        headRefName=f"lane/{issue}", headRefOid=sha, body=f"Fixes #{issue}", files=[],
                        commits=[{"committedDate": "2026-11-26T08:00:00Z"}], comments=[{"body": "VERDICT: PASS", "createdAt": "2026-11-26T08:30:00Z"}]))
        mark = R._approver_mark(pr, sha, [issue]); mark.parent.mkdir(parents=True, exist_ok=True); mark.write_text("code1", encoding="utf-8")   # an approver run of ours for this head ...
        RL.record(pr, sha, "opus", "medium", "approver", "", RUNS)                                                                                 # ... that started
    return out

def run_tick(prs, snapshot, calls, fresh=True):
    """One orch_idle_tick over `prs` with a fake gh; the heavy PR list is refused as too large (the real failure), `pr view` answers per PR.
    fresh=False keeps the 90 s reuse of unchanged PRs a run before made."""
    by = {p["number"]: p for p in prs}
    def gh(*a, **k):
        calls.append(a)
        if a[:2] == ("pr", "list"):
            fields = a[a.index("--json") + 1].split(",")
            if "comments" in fields: return 1, "GraphQL: This query exceeds the maximum limit of 500,000 nodes (node limit)"
            return 0, json.dumps([{f: p[f] for f in fields if f in p} for p in prs])
        if a[:2] == ("pr", "view"):
            p = by[int(a[2])]; return 0, json.dumps({f: p[f] for f in a[a.index("--json") + 1].split(",")})
        if a[:2] == ("issue", "list"): return 0, json.dumps([{"number": 200 + i, "labels": []} for i in range(len(prs))])
        if a[:2] == ("issue", "view"): return 0, json.dumps({"labels": []})
        return 0, "[]"
    sv = W.R.gh
    W.R.gh = gh
    W._pr_snap_reset()
    if fresh: pr_list._heavy.clear(); pr_list._small["until"] = 0.0
    if snapshot:
        ev = threading.Event(); ev.set(); W._pr_snap_box[""] = {"ev": ev, "prs": prs}
    W._orch.update(nudged=0.0, first=0.0, escalated=0.0); nudges.clear()
    try: W.orch_idle_tick(now=NOW, ts=[])
    finally: W.R.gh = sv

def count(n, snapshot, warm=False):
    prs = make_prs(n); calls = []
    if warm: run_tick(prs, snapshot, [])         # a first run fills the 90 s reuse of unchanged PRs (the loop's own earlier read does the same in production)
    run_tick(prs, snapshot, calls, fresh=not warm)
    assert len(nudges) == 1 and all(f"#{1000 + i}" in nudges[0] for i in range(n)), (n, nudges)     # same meaning: every green PASSed PR waits for a review
    return calls

# 1. the loop's snapshot is there: the count is the same for 3 and for 20 PRs, and no per-PR read is made
a, b = count(3, True), count(20, True)
assert len(a) == len(b), (len(a), len(b), a, b)
assert not [c for c in b if c[:2] in (("pr", "view"), ("issue", "view"))], [c for c in b if c[:2] in (("pr", "view"), ("issue", "view"))]
# 2. no snapshot (the step ran before the loop made one), a first run read the PRs a moment ago: the heavy fields are reused, the count does not grow with the PRs
a, b = count(3, False, warm=True), count(20, False, warm=True)
assert len(a) == len(b), (len(a), len(b), a, b)
assert not [c for c in b if c[:2] in (("pr", "view"), ("issue", "view"))], [c for c in b if c[:2] in (("pr", "view"), ("issue", "view"))]
print("ok #5068 gh calls per run:", len(a), "(3 PRs) =", len(b), "(20 PRs)")

# 3. issue labels: a closed issue (not in the open list) is read live, at most the cap per run; the rest is unknown (None), never 'no labels'; an unreadable list never means 'no labels'
one = []
rd = W._issue_labels_reader(read_list=lambda: {1: ["blocked"]}, read_one=lambda n: one.append(n) or ["x"], live_max=2)
assert rd(1) == ["blocked"] and one == []
assert rd(2) == ["x"] and rd(3) == ["x"] and rd(4) is None and rd(5) is None and one == [2, 3]
one.clear(); rd = W._issue_labels_reader(read_list=lambda: None, read_one=lambda n: one.append(n) or ["y"], live_max=1)
assert rd(1) == ["y"] and rd(2) is None and one == [1]
# unknown labels keep the old meaning: the PR waits for the owner (no nudge)
assert W.pass_waits_for_owner({"labels": [], "body": "Fixes #9", "files": []}, lambda n: None) is True
print("ok #5068 issue labels: one list, a capped live fallback, unknown stays unknown")
