"""#5915: while the queued workflow runs are over `ci_queue_limit` the runner starts no new task and merges no main into a PR, and says so.
Seams: ci_queue.why (GitHub is a fake that refuses any other request), runner.start_waits / queue_holds / mech_update / _ci_integrate, watchdog.conflicts_tick.
The other rule of #5915 (superseded main runs are cancelled) is test_tests_workflow_main_concurrency.py. Run: python3 tools/runner/test_ci_queue.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, shutil, sys
from pathlib import Path
import ci_queue as Q

class GH:
    """The runner as ci_queue sees it. run() answers only the real request: the repo's queued runs, total_count."""
    REPO, DRY = "o/r", False
    def __init__(self, queued=0, limit=30):
        self.CFG, self.queued, self.calls, self.told, self.lines = {"ci_queue_limit": limit}, queued, 0, [], []
        self.RUNS = Path(tempfile.mkdtemp(prefix="ciq-"))
    def run(self, cmd, **k):
        assert cmd == ["gh", "api", "repos/o/r/actions/runs?status=queued&per_page=1", "--jq", ".total_count"], cmd
        self.calls += 1
        return (1, "HTTP 502") if self.queued is None else (0, f"{self.queued}\n")
    def tell_orchestrator(self, t): self.told.append(t)
    def log_line(self, t): self.lines.append(t)

T = 1_800_000_000.0
why = lambda g, t: Q.why(g, now=t, read=Q.github(g))

g = GH(31)
w = why(g, T); assert "31 queued" in w and "limit 30" in w and "main" in w, w
assert g.told == [w] and any(w in l for l in g.lines), (g.told, g.lines)
assert why(g, T + 60) == w and g.calls == 1, "one read per TTL: every pick of a pass asks"
assert why(g, T + Q.TTL_S) == w and g.calls == 2 and len(g.told) == 1, "a pause that goes on is said once"
g.queued = 30; assert why(g, T + 2 * Q.TTL_S) == "" and "over" in g.lines[-1], g.lines      # AT the limit is not over it
g.queued = 40; assert why(g, T + 3 * Q.TTL_S) and len(g.told) == 1, "a queue hovering at the limit does not repeat the note within an hour"
g.queued = 3; why(g, T + 4 * Q.TTL_S); g.queued = 40; why(g, T + Q.TELL_S + 1); assert len(g.told) == 2, g.told
assert why(GH(500, limit=0), T) == "", "0 = off"
g = GH(None); assert why(g, T) == "" and why(g, T + 60) == "" and g.calls == 1, "unreadable with no earlier count: no pause, no read per pick"
g = GH(50); why(g, T); g.queued = None
assert why(g, T + Q.TTL_S), "a failed read keeps a recent count"
assert why(g, T + Q.STALE_S + 1) == "", "an old count pauses nothing"
assert Q.why(GH(500)) == "", "a test without its own read asks GitHub nothing"

# ---- the runner
sys.argv.append("--dry-run")
import runner as R
R.DRY = False
labels, lines = [], []
R.set_labels = lambda n, add=(), remove=(): labels.append((n, list(add), list(remove)))
R.log_line = lines.append; R.log_to = lambda log, t: lines.append(t)
R.open_uncovered_blockers = lambda n, body: []; R.same_file_wait = lambda n, body: ""; R.due_hold = lambda n, body: ""
R.gh = lambda *a, **k: (0, "[]"); R.pending_answer = lambda n: False
PRS = {2: {"pr": 20}}
R.resume_lookup = lambda n: PRS.get(n)
R.find_pr = lambda n: (PRS.get(n) or {}).get("pr")
QUEUE = [""]
R.ci_queue_why = lambda: QUEUE[0]
issue = lambda n: {"number": n, "labels": ["in-progress"], "body": "x", "title": "t"}

# new starts: held, given back; a task that already has its PR goes on
assert R.start_waits(issue(1)) == "" and not R.queue_holds(1)
QUEUE[0] = "CI queue: 99 queued runs (limit 30)"
assert R.queue_holds(1) and not R.queue_holds(2)
assert R.start_waits(issue(1)) == "WAITING: " + QUEUE[0] and labels == [(1, [], ["in-progress"])] and "#1 not started: CI queue" in lines[-1], (labels, lines)
assert R.start_waits(issue(2)) == ""

# main into a PR: no merge and no push while the queue is long
ran = []
R.run = lambda cmd, **k: (ran.append(cmd), (1, ""))[1]
REAL_MECH = R.mech_update
assert R.mech_update(7, "lane/7") == (0, "held: " + QUEUE[0], "") and ran == [] and "#7" in lines[-1], (ran, lines)

# the merge step: a PR behind main waits (retry next pass, never BLOCKED); an up-to-date PR still merges
R.BEHIND_BY = lambda pr, sha: {"behind": 3, "current": 0, "unread": None}[sha]
for sha in ("behind", "unread"):
    try: R.queue_merge_hold(7, sha); raise AssertionError("not held: " + sha)
    except R.GateUnreadable as e: assert "CI queue" in str(e) and R.is_transient(e)
R.queue_merge_hold(7, "current")
assert R.main_moved_while_held(7, {"pr": 7, "sha": "behind"}) is False and not R._resume_file(7, "behind_released").exists(), "the one release per head is spent while main cannot be merged in"
import review_log
review_log.head_covered = lambda *a: True
R.carry_main_moves = lambda pr, br, wt, sha, log: sha
R.merge_block = lambda *a, **k: ""
def ask(pr, sha, log, update=None):
    if update: update()
R.merge_ok_wait = ask
updated = []
R.mech_update = lambda pr, br, log=None: (updated.append(pr), (0, "", ""))[1]
try: R._ci_integrate(7, "wt", None, None, "behind", 7, "lane/7"); raise AssertionError("merged a PR that is behind main")
except R.GateUnreadable as e: assert "CI queue" in str(e) and updated == [], (e, updated)
R.merge_ok_wait = lambda pr, sha, log, update=None: None      # no card / approver: the second main-merge point, right before the merge
try: R._ci_integrate(7, "wt", None, None, "behind", 7, "lane/7"); raise AssertionError("merged a PR that is behind main")
except R.GateUnreadable as e: assert "CI queue" in str(e) and updated == [], (e, updated)

# the pass and the alarms name the reason
import reason
got = reason.classify({"lanes": 3}, 2, {1: "ci-queue"}, [], "", "", "", False, False, busy=0, picked=[], dropped={}, results=[])
assert got["code"] == "CI-QUEUE" and got["issues"] == [1], got
assert "ci-queue" in R.refusal_code(T)

# the watchdog's resolve runs merge main into a PR too (which PRs: below)
import watchdog as W, conflicts
W.log = lambda *a: None

# ---- #6427: urgent tasks (prio_ladder.STOPPERS) are not held; unreadable labels are
QUEUE[0] = "CI queue: 99 queued runs (limit 30)"
LABELS = {31: ["P0"], 32: ["main-red"], 33: ["showstopper"], 34: ["P1"], 35: None}      # None = gh could not read them
R.issue_labels = lambda n: LABELS[n]
task = lambda n: {"number": n, "labels": LABELS[n], "body": "x", "title": "t"}

# new starts: the runner pass (queue_holds) and every other start path (start_waits)
for n in (31, 32, 33):
    assert not R.queue_holds(n) and not R.queue_holds(n, LABELS[n]) and R.start_waits(task(n)) == "", n
assert R.queue_holds(34) and R.queue_holds(34, LABELS[34]) and R.start_waits(task(34)).startswith("WAITING: CI queue")
assert R.queue_holds(35) and R.start_waits({"number": 35, "body": "x", "title": "t"}).startswith("WAITING: CI queue")
assert not R.queue_holds(31, None) and R.queue_holds(34, None), "a queue entry without labels: read live"

# every other gate stays for an urgent task
R.open_uncovered_blockers = lambda n, body: [99]
assert "#99" in R.start_waits(task(31))
R.open_uncovered_blockers = lambda n, body: []

# main into the PR: the merge step of an urgent task
pushed = []
R.queue_merge_hold(7, "behind", 31)
for n in (34, 35, None):
    try: R.queue_merge_hold(7, "behind", n); raise AssertionError(f"not held: {n}")
    except R.GateUnreadable: pass
R.mech_update = REAL_MECH
R.mech_root = lambda: (None, "stop here: the hold was passed")
assert R.mech_update(7, "lane/7", urgent=True) == (0, "stop here: the hold was passed", "")
assert R.mech_update(7, "lane/7")[1].startswith("held: ")
assert R.urgent_kw(31) == {"urgent": True} and R.urgent_kw(34) == {} == R.urgent_kw(35)

R.merge_ok_wait = lambda pr, sha, log, update=None: None
def merged_main(pr, br, log=None, urgent=False):
    pushed.append(urgent); return (2, "STOP after the main merge", "")
R.mech_update = merged_main
assert R._ci_integrate(31, "wt", None, None, "behind", 7, "lane/7") == (2, "STOP after the main merge") and pushed == [True], pushed
R.mech_update = lambda pr, br, log=None, urgent=False: (0, "", "")      # the main merge did not happen: still behind
try: R._ci_integrate(31, "wt", None, None, "behind", 7, "lane/7"); raise AssertionError("merged an urgent PR that is behind main")
except R.GateUnreadable as e: assert "behind main" in str(e), e

# Main can advance again while the checks on the updated head run.
from contextlib import nullcontext
from unittest.mock import patch
import merge

updated_head = "a" * 40
merge_attempts = []
behind = [0]
R.BEHIND_BY = lambda pr, sha: behind[0] if sha == updated_head else 3
R.mech_update = lambda pr, br, log=None, urgent=False: (0, "", updated_head if urgent else "")
reviewed_pr = json.dumps({"headRefOid": updated_head, "state": "OPEN", "mergeable": "MERGEABLE", "files": [{"path": "tools/x.py"}],      # #6041: a reviewed head
                          "commits": [{"committedDate": "2030-01-01T01:00:00Z"}],
                          "comments": [{"body": "VERDICT: PASS\nTEST: T0", "createdAt": "2030-01-01T02:00:00Z", "author": {"login": "igalgerman"}}]})
R.gh = lambda *a, **k: (0, "diff --git a/tools/x.py b/tools/x.py\n+x = 1\n" if a[:2] == ("pr", "diff") else reviewed_pr)
R.cached_checks = lambda *a: lambda: [{"name": "tests", "bucket": "pass"}]

def green_checks(*args):
    behind[0] = 1
    return [{"name": "tests", "bucket": "pass"}]

with (
    patch.object(R.time, "sleep"),
    patch.object(merge, "main_lock", return_value=nullcontext()),
    patch.object(merge, "main_merge_hold", return_value=""),
    patch.object(merge, "checked_merge", side_effect=lambda *a, **k: (merge_attempts.append(k["sha"]), (0, ""))[1]),
    patch.object(merge, "APPROVER_NOTICE"),
    patch.object(R, "OWNER_GATE_NOTE"),
    patch.object(R, "not_here", return_value=""),
):
    assert R._ci_integrate(31, "wt", None, None, "behind", 7, "lane/31") == (0, "merged PR #7")
    assert merge_attempts == [updated_head], merge_attempts
    R.cached_checks = lambda *a: green_checks
    try:
        R._ci_integrate(31, "wt", None, None, "behind", 7, "lane/31")
        raise AssertionError("merged after main advanced during CI")
    except R.GateUnreadable as e:
        assert "behind main" in str(e), e
    rc, why = merge.merge_pr(7, sha=updated_head)
    assert rc == 1 and "behind main" in why, (rc, why)
    assert merge_attempts == [updated_head], merge_attempts
R.BEHIND_BY = lambda pr, sha: {"behind": 3, "current": 0, "unread": None}[sha]

# the release of a head held behind main
assert R.main_moved_while_held(31, {"pr": 7, "sha": "behind"}) is True
assert R.main_moved_while_held(34, {"pr": 7, "sha": "behind"}) is False

# the other main merges of a task's PR: before a fix round and before a resolve run
import watchdog as W2
seen = []
rec = lambda pr, br, log=None, urgent=False: (seen.append(urgent), (0, "", ""))[1]
R.mech_update = rec
R.fix_premerge(31, 7, "lane/31"); R.fix_premerge(34, 7, "lane/34")
W2.mech_first({"n": 31, "pr": 7, "branch": "lane/31"}); W2.mech_first({"n": 34, "pr": 7, "branch": "lane/34"})
assert seen == [True, False, True, False], seen

# the stall count: an urgent task is ready, ordinary ones alone stay refused as ci-queue
real_pass = R._pass_now_cached
R.gate = lambda i: (i, []); R.untrusted_not_ready = lambda i: i
import ready_hold
ready_hold.split = lambda issues, *a, **k: {"startable": [i["number"] for i in issues], "core": [], "owner": []}
R._pass_now_cached = lambda issues, refuse: [i for i in issues if not (refuse and refuse(i["number"]))]
R.refusal_code = lambda now=None: "ci-queue"
got = R.stall_counts([task(31), task(34)])
assert got["ready"] == 1 and not got["refusal"], got
got = R.stall_counts([task(34)])
assert got["ready"] == 0 and got["refusal"] == "ci-queue", got
got = R.stall_counts([task(31)], refuse=lambda n: True)
assert got["ready"] == 0, ("another refusal still holds an urgent task", got)

# conflict resolve runs: only an urgent task's PR
import importlib
importlib.reload(conflicts)
dirty = lambda pr, n: {"number": pr, "headRefName": f"lane/{n}", "headRefOid": "h", "mergeable": "CONFLICTING", "autoMergeRequest": {}, "comments": []}
acts = conflicts.decide([dirty(71, 31), dirty(74, 34), dirty(75, 35)], set(), set(), st := {}, held=lambda n: not R.ci_urgent(n))
assert [a["n"] for a in acts] == [31] and list(st) == ["71"], (acts, st)
kw = {}
conflicts.tick = lambda *a, **k: (kw.update(k), [])[1]
W.conflicts_tick([])
assert kw["held"](34) and kw["held"](35) and not kw["held"](31), "the watchdog holds ordinary PRs only"
QUEUE[0] = ""
W.conflicts_tick([]); assert not kw["held"](34), "queue short: nothing is held"
shutil.rmtree(os.environ["RUNNER_RUNS"], ignore_errors=True)
print("ok #5915 long CI queue: no new start, no main into a PR, said once")
