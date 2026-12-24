"""#5451: the #3809 check (main changed a file of the PR after its CI started) in the runner's own merge and arm steps, and on the PC.
PR 5362 merged without it and main went red. (1) the check reads the start time of the checks on the PC too (REST, pr_rest); (2) the runner's merge step: main is
merged in, CI runs again, the merge follows, never BLOCKED. Run: python3 tools/runner/test_5451_merge_step.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, sys
import time as real_time
sys.argv.append("--dry-run")
import runner as R, merge as MG, merge_rules as MR, pr_rest, review_log

H = ["a" * 40, "b" * 40]
START = ["2030-01-01T12:00:00Z", "2030-01-01T14:00:00Z"]       # the CI start of the reviewed head, and of the head with main merged in

class World:
    """GitHub: PR 7 (tools/x.py), its checks by REST, and one later commit on main (seen from the `at`-th look)."""
    def __init__(self, main=("tools/x.py",), at=1, pending=0):
        self.head, self.main, self.at, self.pending = 0, list(main), at, pending
        self.calls, self.merged, self.looks = [], "", 0
    def gh(self, *a, **k):
        self.calls.append(a)
        if a[0] == "api": return self.api(a[1])
        if a[:2] == ("pr", "merge"):
            if "--disable-auto" in a: return 0, ""
            if "--auto" in a: return (0, "") if self.pending else (1, "Pull request is in clean status")
            self.merged = a[a.index("--match-head-commit") + 1]; return 0, ""
        if a[:2] == ("pr", "checks"):
            self.pending = max(0, self.pending - 1)
            return 0, json.dumps([{"name": "tools", "bucket": "pending" if self.pending else "pass"}])
        if a[:2] == ("pr", "view"):                            # the shared snapshot: one nameless check, no start time
            return 0, json.dumps({"state": "MERGED" if self.merged else "OPEN", "mergeable": "MERGEABLE", "headRefOid": H[self.head], "isDraft": False, "labels": [], "body": "",
                                  "files": [{"path": "tools/x.py"}], "statusCheckRollup": [{"state": "SUCCESS", "conclusion": "SUCCESS"}]})
        return 0, ""
    def api(self, p):
        if "/commits?" in p:
            self.looks += 1
            return 0, json.dumps(["c" * 40] if self.head == 0 and self.looks >= self.at else [])
        if p.endswith("c" * 40): return 0, json.dumps(self.main)
        if p.endswith("/pulls/7"): return 0, json.dumps({"number": 7, "state": "open", "head": {"sha": H[self.head]}})
        if "/pulls/7/files" in p: return 0, json.dumps([{"filename": "tools/x.py"}])
        if "/check-runs" in p:
            return 0, json.dumps({"check_runs": [{"name": "tools", "status": "completed", "conclusion": "success", "started_at": START[self.head],
                                                  "completed_at": START[self.head], "check_suite": {"id": 1}}]})
        if "/actions/runs" in p: return 0, json.dumps({"workflow_runs": [{"check_suite_id": 1, "name": "tests"}]})
        return 1, "HTTP 404"
    def merges(self): return [a for a in self.calls if a[:2] == ("pr", "merge") and "--disable-auto" not in a]

# ---- (1) on the PC the checks of a PR are built from REST or come from the snapshot: without the start time the check never refused anything
w = World()
rc, out = pr_rest.view("7", "o/r", ["statusCheckRollup"], lambda c: w.gh(*c[1:]))
assert MR.ci_started(json.loads(out)["statusCheckRollup"]) == START[0], out
R.merge_block = lambda *a, **k: ""
rc, line = MG.merge_pr("7", gh=w.gh)
assert rc == 1 and "tools/x.py" in line and not w.merges(), (rc, line)

# ---- (2) the runner's own merge step
review_log.head_covered = lambda *a, **k: True
R.carry_main_moves = lambda pr, br, wt, sha, log=None: sha
R.merge_ok_wait = R.APPROVER_NOTICE = lambda *a, **k: None
R.run = lambda *a, **k: (0, "")
R.cached_checks = lambda pr, real, rollup: real
CLOCK = [0.0]
class Clock:
    def __getattr__(self, name): return getattr(real_time, name)
    def time(self): return CLOCK[0]
    def sleep(self, s): CLOCK[0] += s
R.time = Clock()

def step(w, update=None):
    """The merge step of PR 7 -> (its result or exception, how often main was merged in after the step's own first update)."""
    ups = []
    def mech_update(pr, br, log=None):
        ups.append(1)
        if len(ups) == 1: return 0, "", ""                     # up to date when the step starts; main moves after it
        if update: return update
        w.head = 1; return 0, "", H[1]
    R.gh, R.mech_update = w.gh, mech_update
    try: res = R._ci_integrate(5, "wt", None, None, H[0], 7, "lane/5")
    except R.GateUnreadable as e: res = e
    return res, len(ups) - 1

w = World(); res, ups = step(w)
assert res == (0, "merged PR #7") and ups == 1 and w.merged == H[1], (res, ups, w.merged)
assert all(H[1] in a for a in w.merges()), "the head with the stale CI is neither merged nor armed"

# main changes the file while the PR is armed and its CI still runs: GitHub would merge it on that CI, so it is disarmed and updated
w = World(at=2, pending=6); res, ups = step(w)
assert res == (0, "merged PR #7") and ups == 1 and w.merged == H[1], (res, ups, w.merged)
assert any("--auto" in a and H[0] in a for a in w.merges()) and any("--disable-auto" in a for a in w.calls), w.calls

# no shared file: merged as before, nothing updated
w = World(main=("docs/z.md",)); res, ups = step(w)
assert res == (0, "merged PR #7") and ups == 0 and w.merged == H[0], (res, ups, w.merged)

# main cannot be merged in right now: tried again on the next pass, never BLOCKED / STUCK
w = World(); res, ups = step(w, update=(0, "no worktree", ""))
assert isinstance(res, R.GateUnreadable) and R.is_transient(res) and "tools/x.py" in str(res) and not w.merges(), (res, w.merges())

# a real conflict goes to the resolver, as with every update
w = World(); res, ups = step(w, update=(2, "CONFLICTS:\ntools/x.py", ""))
assert res[0] == 2 and not w.merges(), res
print("OK test_5451_merge_step")
