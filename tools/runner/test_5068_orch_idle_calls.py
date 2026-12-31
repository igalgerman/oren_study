"""#5068: tail steps of the watchdog made one gh call per open PR several times over: a refused heavy PR list = one `gh pr view` per PR (~5 REST calls each) on EVERY step that reads the list
(orch_idle, main_only_carry, mergegap, red_stale, name_redo: abandoned at their 120 s limit), plus orch_idle_tick's own `gh issue view` per issue of every PASSed PR and
`gh pr view --json comments` per approver-marked PR. Now step() reads the list with the heavy-field reuse (all steps but LIVE_PR_STEPS), one reader refills for all, the issue labels
come from the ONE open-issue list and the approver's comments from the PR list.
This test counts the gh calls with a fake gh and fails with the list of steps whose calls grow with the number of PRs. It sends nothing (alarm, tell, hc are fakes).
Run: python3 tools/runner/test_5068_orch_idle_calls.py"""
import os, tempfile, sys, json, threading
os.environ["RUNNER_RUNS"] = RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.argv.append("--dry-run")
import runner as R, watchdog as W, pr_list, review_log as RL, mergegap, red_stale, name_redo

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

# Keep the separate PR action out of the scan's read count.
import alarm_do
alarm_do.pr_action = lambda n, io: (f"PR #{n}: refused for this test", False)
W.bg_run = lambda name, fn, *args: fn(*args)

def run_tick(prs, calls, fresh=True):
    """One orch_idle_tick over `prs` with a fake gh; the heavy PR list is refused as too large (the real failure), `pr view` answers per PR.
    fresh=False keeps the reuse (watchdog.PR_HEAVY_REUSE_S) of unchanged PRs a run before made."""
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
    nudges.clear()
    W.NUDGED_HEADS.unlink(missing_ok=True)      # each run is a first nudge (#2885: a head is nudged once)
    try:
        with pr_list.reusing(W.PR_HEAVY_REUSE_S): W.orch_idle_tick(now=NOW, ts=[])      # what step() sets for a tail step
    finally: W.R.gh = sv

def count(n, warm=True):
    prs = make_prs(n); calls = []
    if warm: run_tick(prs, [])                   # an earlier read (the loop's own, or another step's) filled the reuse of unchanged PRs
    run_tick(prs, calls, fresh=not warm)
    assert len(nudges) == 1 and all(f"#{1000 + i}" in nudges[0] for i in range(n)), (n, nudges)     # same meaning: every green PASSed PR waits for a review
    return calls

# 1. orch_idle_tick after another reader filled the reuse: the count is the same for 3 and for 20 PRs, and no per-PR read is made
a, b = count(3), count(20)
assert len(a) == len(b), (len(a), len(b), a, b)
assert not [c for c in b if c[:2] in (("pr", "view"), ("issue", "view"))], [c for c in b if c[:2] in (("pr", "view"), ("issue", "view"))]
print("ok #5068 orch_idle_tick gh calls per run:", len(a), "(3 PRs) =", len(b), "(20 PRs)")

# 2. every tail step that reads the open-PR list: ONE step fills the reuse (that costs per PR), the others after it make no per-PR call, for 3 and for 20 PRs.
#    The steps run through W.step (the real context). The list of steps whose calls grow with the PRs is the failure text.
def step_reads(n):
    prs = make_prs(n); views = []
    def gh(*a, **k):
        if a[:2] == ("pr", "list"):
            fields = a[a.index("--json") + 1].split(",")
            if "comments" in fields: return 1, "GraphQL: This query exceeds the maximum limit of 500,000 nodes"
            return 0, json.dumps([{f: p.get(f, []) for f in fields} for p in prs])
        if a[:2] == ("pr", "view"): views.append((cur[0], int(a[2]))); return 0, json.dumps({f: next(p for p in prs if p["number"] == int(a[2])).get(f, []) for f in a[a.index("--json") + 1].split(",")})
        return 0, "[]"
    reads = {"orch_idle_tick": lambda: W._pl_read("number,title,labels,isDraft,autoMergeRequest,statusCheckRollup,updatedAt,createdAt,headRefName,headRefOid,body,commits,comments,files"),
             "main_only_carry_tick": lambda: W._pl_read("number,isDraft,headRefName,headRefOid,body"),
             "mergegap_tick": lambda: W._pl_read(mergegap.FIELDS),
             "red_stale_tick": lambda: pr_list.read(W.R.gh, red_stale.FIELDS),
             "name_redo_tick": lambda: name_redo.list_prs(W.R.gh)}
    live = {"review_gap_tick": lambda: W._pl_read("number,isDraft,labels,autoMergeRequest,statusCheckRollup,updatedAt,createdAt,headRefName,headRefOid,body,comments,commits"),
            "merge_ok_sweep_tick": lambda: W._pl_read("number,title,labels,isDraft,mergeable,headRefOid,body,statusCheckRollup,commits,comments,files,baseRefName")}
    cur = [""]; sv = W.R.gh; W.R.gh = gh; pr_list._heavy.clear(); pr_list._small["until"] = 0.0
    try:
        for name, fn in {**reads, **live}.items():
            cur[0] = name; W.step(name, fn, limit=60)
    finally: W.R.gh = sv
    per = {}
    for who, _ in views: per[who] = per.get(who, 0) + 1
    return per
p3, p20 = step_reads(3), step_reads(20)
first = next(iter(p20))
grown = sorted(k for k in set(p3) | set(p20) if p3.get(k, 0) != p20.get(k, 0) and k != first and k not in ("review_gap_tick", "merge_ok_sweep_tick"))
assert not grown, f"steps whose per-PR calls grow with the PRs: {grown} (3 PRs {p3}, 20 PRs {p20})"
assert p20.get("review_gap_tick") == 20 and p20.get("merge_ok_sweep_tick") == 20, ("the live steps (a head decision) still read every PR", p20)
print("ok #5068 per-step PR reads: 3 PRs", p3, "20 PRs", p20)

# 2b. step() gives the reuse to every step but the live ones
seen = {}
for nm in ("orch_idle_tick", "mergegap_tick", "red_stale_tick", "review_gap_tick", "merge_ok_sweep_tick", "ci_gate_tick"):
    W.step(nm, lambda nm=nm: seen.__setitem__(nm, getattr(pr_list._ctx, "s", 0)), limit=30)
assert {k for k, v in seen.items() if v} == {"orch_idle_tick", "mergegap_tick", "red_stale_tick"} and all(seen[k] == 0 for k in W.LIVE_PR_STEPS), seen

# 3. issue labels: a closed issue (not in the open list) is read live, at most the cap per run; the rest is unknown (None), never 'no labels'; an unreadable list never means 'no labels'
one = []
rd = W._issue_labels_reader(read_list=lambda: {1: ["blocked"]}, read_one=lambda n: one.append(n) or ["x"], live_max=2, kept={})
assert rd(1) == ["blocked"] and one == []
assert rd(2) == ["x"] and rd(3) == ["x"] and rd(4) is None and rd(5) is None and one == [2, 3]
one.clear(); rd = W._issue_labels_reader(read_list=lambda: None, read_one=lambda n: one.append(n) or ["y"], live_max=1, kept={})
assert rd(1) == ["y"] and rd(2) is None and one == [1]
# 3b. asked twice = read once; the next run starts from the kept answers, so it reaches the issues past the cap; a failed read is asked again
one.clear(); kept = {}; mk = lambda: W._issue_labels_reader(read_list=lambda: {}, read_one=lambda n: one.append(n) or (None if n == 9 and one.count(9) == 1 else ["z"]), live_max=2, kept=kept)
rd = mk(); assert [rd(n) for n in (2, 2, 3, 4)] == [["z"], ["z"], ["z"], None] and one == [2, 3], one
rd = mk(); assert [rd(n) for n in (2, 3, 4)] == [["z"]] * 3 and one == [2, 3, 4], one
rd = mk(); assert rd(9) is None and rd(9) == ["z"], "a failed read is not kept"
# unknown labels keep the old meaning: the PR waits for the owner (no nudge)
assert W.pass_waits_for_owner({"labels": [], "body": "Fixes #9", "files": []}, lambda n: None) is True
print("ok #5068 issue labels: one list, a capped live fallback, unknown stays unknown")
