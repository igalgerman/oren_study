"""#5066: a merge refused only because the PR is stacked on an unmerged PR (#3047) is a WAIT, never 'merge step failed' + blocked + needs-orchestrator:
the issue keeps its ready label, takes no lane and no auto-resume while the parent is unmerged, and merges once the parent PR merged
(also when the parent ISSUE stays open: a rolling 'Follow-up (' list never closes). Run: python3 tools/runner/test_5066_stack_wait.py"""
import os, json, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import runner as R, restfake

N, PARENT = 5049, 4870
(R.RUNS / str(N)).mkdir(parents=True, exist_ok=True)
R._resume_file(N, "stacked_on").write_text(json.dumps({str(PARENT): {"pr": 4919, "sha": "a" * 40}}))
world = {"issue": "OPEN", "pr": "OPEN", "head": f"lane/{PARENT}"}
def gh(*a, **k):
    if a[:2] == ("issue", "view"): return 0, json.dumps({"state": world["issue"], "labels": [], "title": "Follow-up (runner): rolling list"})
    if a[:3] == ("pr", "view", "4919"): return 0, json.dumps({"state": world["pr"], "headRefName": world["head"], "body": ""})
    return 0, ""
R.gh = gh
def fresh(): R._STACK_CACHE.clear()

# 1. the guard: the parent's PR decides, not only its issue
why = R.stack_refusal([N])
assert "stacked on #4870" in why, why
world["pr"] = "MERGED"
assert R.stack_refusal([N]) == "", "the parent PR merged: free, although the rolling issue stays open"
world["head"] = "lane/77"
assert R.stack_refusal([N]), "a merged PR that is not the parent's releases nothing"
world.update(pr="CLOSED", head=f"lane/{PARENT}")
assert R.stack_refusal([N]), "closed without a merge is not merged"
world["pr"] = "OPEN"

# 2. the run that meets the refusal ends WAITING: no block, no needs-orchestrator
msg = R.integrate_failure(7, f"PR #5051: {why}")
did, labels = [], []
keep = {k: getattr(R, k) for k in ("run", "stat", "set_where", "set_labels", "remove_worktree", "close_windows", "block", "fresh_remote")}
start = R.remote.start
R.run = restfake.wrap(lambda cmd, *a, **k: (0, '{"comments": []}' if cmd[1:3] == ["issue", "view"] else "")); R.set_where = lambda *a: None; R.remove_worktree = lambda *a, **k: None; R.close_windows = lambda n: None
R.fresh_remote = lambda force=False: R.remote
R.stat = lambda n, lane, ev, **k: did.append((ev, k.get("why")))
R.set_labels = lambda n, add=(), remove=(): labels.append((tuple(add), tuple(remove)))
R.block = lambda *a, **k: did.append(("BLOCK", a))
def refuse(text):
    def f(*a, **k): raise R.Blocked(text)
    return f
try:
    R.remote.start = refuse(msg)
    res = R.process_locked({"number": N, "labels": ["pack"]}, "remote")
    assert res.startswith("WAITING") and not [d for d in did if d[0] in ("BLOCK", "blocked")], (res, did)
    assert ("waiting", "stacked") in did and ((), ("in-progress",)) in labels, (did, labels)
    assert not R._resume_file(N, "merge_ok_hold").exists(), "it does not wait for the owner: no owner hold"
    # a real merge failure is still a block
    did.clear(); R.remote.start = refuse("merge step failed: no open PR for issue #12")
    assert R.process_locked({"number": N, "labels": ["pack"]}, "remote").startswith("BLOCKED") and [d for d in did if d[0] == "BLOCK"], did
finally:
    for k, v in keep.items(): setattr(R, k, v)
    R.remote.start = start

# 3. while the parent is unmerged the reviewed PR starts nothing: no slot, no run, no auto-resume, no resume count
R._resume_file(N, "resume").unlink(missing_ok=True)
ok = {"pr": 5051, "mergeable": "MERGEABLE", "verdict": "VERDICT: PASS", "sha": "b" * 40, "test": "TEST: PASS"}
look = lambda info: lambda n: dict(info)
ready = lambda: [{"number": N, "labels": ["ready-for-agent", "pack"]}]
blocked = lambda: [{"number": N, "labels": ["blocked", "needs-orchestrator", "pack"]}]
said = []
resume = lambda info: R.auto_resume(blocked(), look(info), lambda *a, **k: None, lambda *a: said.append(a), said.append)
fresh()
assert R.pr_waits(N, look(ok)) and R.open_pr_resumes(ready(), look(ok)) == []
R.set_resume(N, "merge", "", ok["sha"])
assert R.pr_waits(N, look(ok)) and R.open_pr_resumes(ready(), look(ok)) == [], "a stored merge step waits too"
R._resume_file(N, "resume").unlink()
assert resume(ok) == [] and said == [] and R._count(N, "resumes") == 0, said
# work the parent does not stop goes on: a conflict, a FIX, a missing review
for part in ({"mergeable": "CONFLICTING"}, {"verdict": "VERDICT: FIX 1. a.py:1 wrong"}, {"verdict": ""}):
    assert not R.pr_waits(N, look({**ok, **part})), part
# an issue that is not stacked is untouched
assert not R.pr_waits(77, look(ok))

# 4. the parent PR merges: the next look starts the merge step, a blocked one is resumed
world["pr"] = "MERGED"; fresh()
assert not R.pr_waits(N, look(ok)) and [c["number"] for c in R.open_pr_resumes(ready(), look(ok))] == [N]
R._resume_file(N, "resume").unlink(missing_ok=True)
assert resume(ok) == [(N, "merge")]
print("ok #5066 a stacked PR waits for its parent, never blocked")
