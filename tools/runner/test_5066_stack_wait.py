"""#5066: a merge refused only because the PR is stacked on an unmerged PR (#3047) is a WAIT, never 'merge step failed' + blocked + needs-orchestrator:
the issue keeps its ready label, takes no lane and no auto-resume while the parent is unmerged, and merges once the parent PR merged
(also when the parent ISSUE stays open: a rolling 'Follow-up (' list never closes). Run: python3 tools/runner/test_5066_stack_wait.py"""
import os, json, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import runner as R, restfake
R.HIS_REASON = lambda pr, log=None: ""      # #6493: tested in test_6493_owner_gate.py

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
stats = []
R.stat = lambda n, lane, ev, **k: (did.append((ev, k.get("why"))), stats.append(k))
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
    # #6372: the stats line says whether the wait is the owner's (F3 leaves only that out); an approver wait is factory time
    for kw, want in (({"owner": True}, True), ({"model": True}, False)):
        def wait(*a, **k): raise R.MergeOkWaiting("waits (merge-OK)", pr=5051, sha="b" * 40, issues=[N], **kw)
        did.clear(); stats.clear(); R.remote.start = wait
        assert R.process_locked({"number": N, "labels": ["pack"]}, "remote").startswith("WAITING") and ("waiting", "merge-OK") in did, did
        assert [bool(k.get("owner")) for k in stats if k.get("why") == "merge-OK"] == [want], (kw, stats)
        R._resume_file(N, "merge_ok_hold").unlink(missing_ok=True)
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

# 5. #5425: one answer everywhere for a PR rebuilt from main: the guard, the "wait, no lane" check, and the pure count of health and board
import runner_stack as RS
CH, NEW = "b" * 40, "e" * 40
world.update(pr="OPEN", child=CH, shared=[])
def gh2(*a, **k):
    if a[0] != "api": return gh(*a, **k)
    path = a[1].partition("?")[0]
    if "/compare/" in path: return 0, "ahead" if world["shared"] else "diverged"
    child = "/pulls/5051" in path; head = world["child"] if child else "a" * 40
    shas = [*(world["shared"] if child else []), head]
    if path.endswith("/commits"): return 0, json.dumps([{"sha": s} for s in shas] if "page=1" in a[1].split("&") else [])
    return 0, json.dumps({"body": "", "commits": len(shas), "head": {"ref": f"lane/{N if child else PARENT}", "sha": head}, "base": {"ref": "main"}})
R.gh = gh2
def answers():
    """(guard, wait check, health and board): True = held. The PR list is what the shared cache shows."""
    fresh(); prs = [{"number": 5051, "state": "OPEN", "headRefName": f"lane/{N}", "headRefOid": world["child"], "body": f"Fixes #{N}"}]
    return bool(R.stack_refusal([N], pr=5051, sha=world["child"])), R.stack_waits(N, {**ok, "sha": world["child"]}), bool(RS.stack_holders(N, prs, {N, PARENT}, R.RUNS))
assert answers() == (False, False, False), answers()
assert R.stack_why(N, look(ok)) == ""
world.update(child=NEW, shared=["a" * 40])            # a new head that merged the parent branch in
prs = [{"number": 5051, "state": "OPEN", "headRefName": f"lane/{N}", "headRefOid": NEW, "body": f"Fixes #{N}"}]
assert RS.stack_holders(N, prs, {N, PARENT}, R.RUNS) == {PARENT}, "the stored release is only for the head it was checked on"
assert answers() == (True, True, True), answers()
print("ok #5066 a stacked PR waits for its parent, never blocked")

# #6379: issues named by a PR can carry records pointing back to that PR.
from merge import pr_issues

root, root_pr = 5370, 6362
refs = (5397, 5499, 5494, 5311)
for issue in refs:
    (R.RUNS / str(issue)).mkdir(exist_ok=True)
    R._resume_file(issue, "stacked_on").write_text(json.dumps({str(root): {"pr": root_pr, "sha": CH}}))
body = f"Fixes #{root}\n" + "\n".join(f"Refs #{issue}" for issue in refs)
options = {"state": lambda _: "OPEN", "labels": lambda _: [], "merged": lambda *_: False, "sha": CH}
assert "stacked on #5370" in R.stack_refusal(pr_issues(body), pr=6363, **options)
refusal = R.stack_refusal(pr_issues(body), pr=root_pr, **options)
assert not refusal, refusal

# Use a distinct branch issue so the reader must compare PR numbers.
branch_issue = 6350
pull = {"number": root_pr, "state": "OPEN", "headRefName": f"lane/{branch_issue}", "body": body}
for released in (True, False):
    assert RS.stack_holders(branch_issue, [pull], {root, *refs}, R.RUNS, released=released) == set()
    assert RS.stack_holders(branch_issue, [{**pull, "number": 6363}], {root, *refs}, R.RUNS, released=released) == {root}
print("ok #6379 a PR cannot hold its own merge")

# #6379 (reopened): the hand merge command passes the PR as text, the record holds a number.
assert "stacked on #5370" in R.stack_refusal(pr_issues(body), pr="6363", **options)
refusal = R.stack_refusal(pr_issues(body), pr=str(root_pr), **options)
assert not refusal, refusal
for released in (True, False):
    assert RS.stack_holders(branch_issue, [{**pull, "number": str(root_pr)}], {root, *refs}, R.RUNS, released=released) == set()
# the status line reads the cached PR list: the PR does not wait for itself there either
R.blocker_open = lambda b: True
for cached_number in (root_pr, str(root_pr)):
    R.cached_prs = lambda: [{"number": cached_number}]
    for pr in (root_pr, str(root_pr)):
        assert not R.stack_waits(refs[0], {**ok, "pr": pr, "sha": CH}), repr(pr)
    assert R.stack_waits(refs[0], {**ok, "pr": 6363, "sha": CH}), "another PR stacked on the open 6362 still waits"
print("ok #6379 the text form of the PR number")

# Exercise the same merge guard as the hand command, with the PR number as text.
from unittest.mock import patch

def read_merge_fixture(*args, **kwargs):
    if args[:2] == ("issue", "view"):
        return gh(*args, **kwargs)
    if args[:3] == ("pr", "view", str(root_pr)) and "isDraft" in args[-1]:
        return 0, json.dumps({
            "isDraft": False, "labels": [{"name": "owner-merge"}], "body": body,
            "files": [], "headRefName": f"lane/{root}", "headRefOid": CH,
        })
    if args[:3] == ("pr", "view", str(root_pr)):
        return 0, json.dumps({"state": "OPEN"})
    if args[0] == "api" and "/compare/" in args[1]:
        return 0, "identical"
    raise AssertionError(args)

with patch.multiple(R, gh=read_merge_fixture, not_here=lambda: "",
                    with_patches=lambda pr, data, log: data,
                    ISSUE_LABELS=lambda *args: [],
                    owner_allow=lambda *args: (True, False, "")), patch.object(R, "head_gate", return_value=None) as head_gate:
    refusal = R.merge_block(str(root_pr))
    assert not refusal, refusal
    head_gate.assert_called_once_with(str(root_pr), CH, body, body, False, False, False)

# Status reports only the real parent when both records are present.
other_issue, other_pr = 5369, 6361
R._resume_file(refs[0], "stacked_on").write_text(json.dumps({
    str(root): {"pr": root_pr, "sha": CH},
    str(other_issue): {"pr": other_pr, "sha": NEW},
}))
R.cached_prs = lambda: [{"number": root_pr}, {"number": other_pr}]
why = R.stack_why(refs[0], look({**ok, "pr": str(root_pr), "sha": CH}))
assert why == f"stacked on #{other_issue}, its PR is not merged", why
