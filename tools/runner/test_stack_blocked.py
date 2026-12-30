"""#3047: work that waits for the owner is not work and must not stop other work from starting.
Run: python3 tools/runner/test_stack_blocked.py"""
import os, json, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import runner as R, ready_hold as RH; R.FACTORY_MAX = 100   # #3766
R.HIS_REASON = lambda pr, log=None: ""      # #6493: tested in test_6493_owner_gate.py
from pathlib import Path

def iss(n, *labels, body=""): return {"number": n, "labels": ["ready-for-agent", "pack", *labels], "body": body, "createdAt": f"2026-12-0{n % 9 + 1}T00:00:00Z", "title": f"t{n}"}
def hold(n, pr=900):
    (R.RUNS / str(n)).mkdir(parents=True, exist_ok=True)
    R._resume_file(n, "merge_ok_hold").write_text(json.dumps({"pr": pr, "sha": "a" * 40, "issues": [n]}))
def unhold(n): R._resume_file(n, "merge_ok_hold").unlink(missing_ok=True)

# Acceptance 5: ALL ready work waits for the owner (#10's PR holds the owner merge-OK) and #11 is blocked only behind it: #11 starts.
hold(10)
backlog = [iss(10, "no-automerge", "in-progress"), iss(11, body="Blocked by: #10"), iss(12, body="Blocked by: #11")]
assert R.owner_waiting() == {10: {"pr": 900, "sha": "a" * 40}}, R.owner_waiting()
picks = R.select(backlog, 2, open_nums=R.pending_nums(backlog))
assert [c["number"] for c in picks] == [11], [c["number"] for c in picks]        # #12 waits behind #11, which has no PR yet: a chain is NOT stacked
assert RH.split(backlog, [], 1, runner=R)["startable"] == [11]                    # the status / alarm counts #11 as startable work

# a blocker that is open and NOT waiting for the owner still blocks
unhold(10)
b2 = [iss(10), iss(11, body="Blocked by: #10")]
assert [c["number"] for c in R.select(b2, 2, open_nums=R.pending_nums(b2))] == [10]

# one waiting blocker and one plain open blocker: still blocked (not safe)
hold(10); b3 = [iss(10, "in-progress"), iss(13), iss(11, body="Blocked by: #10, #13")]
assert [c["number"] for c in R.select(b3, 3, open_nums=R.pending_nums(b3))] == [13]

# the worker is told to stack on the blocker's PR head; the marker is written once
unhold(10); hold(10, pr=2988)
c = iss(11, body="Blocked by: #10")
assert R.note_stack(c) == {10: {"pr": 2988, "sha": "a" * 40}}
t = R.remote_worker_prompt(11, "pack")
assert "pull/2988/head" in t and "#10" in t and "stack" in t.lower(), t[-900:]
assert "pull/" not in R.remote_worker_prompt(77, "pack")                           # an ordinary issue: no stack note
# no waiting blocker -> no marker
assert R.note_stack(iss(14, body="Blocked by: #99")) == {}

# the merge guard: a stacked PR is refused while its blocker is still open, allowed once it is closed
state = {10: "OPEN"}
assert "stacked on #10" in R.stack_refusal([11], state=lambda b: state[b], labels=lambda b: [], merged=lambda b, v: False)
assert R.stack_refusal([11], state=lambda b: "CLOSED", labels=lambda b: [], merged=lambda b, v: False) == ""
assert R.stack_refusal([11], state=lambda b: "OPEN", labels=lambda b: ["later"], merged=lambda b, v: False) == ""    # 'later' counts as done (#465)
assert R.stack_refusal([77], state=lambda b: "OPEN", labels=lambda b: [], merged=lambda b, v: False) == ""           # never stacked: no guard

# ---------- #5425: a PR rebuilt from main is not held by its old stack record; a really stacked one is ----------
import re
P, C, OLD = "a" * 40, "c" * 40, "0" * 39      # the recorded parent head, the child head, a prefix for the parent's older commits
def world(**kw):
    """GitHub as the guard sees it: the parent PR 2988 of #10 (three commits, the last is P), the child PR 3001 of #11 (one commit C). commits = the PR's own count."""
    w = {"issue": "OPEN", "compare": "diverged", "calls": [],
         2988: {"ref": "lane/10", "base": "main", "head": P, "shas": [OLD + "1", OLD + "2", P], "body": ""},
         3001: {"ref": "lane/11", "base": "main", "head": C, "shas": [C], "body": "Fixes #11"}}
    for k, v in kw.items(): w[int(k[1:])].update(v) if k[1:].isdigit() else w.update({k: v})
    return w
def fake(w):
    def gh(*a, **k):
        w["calls"].append(a)
        if a[:2] == ("issue", "view"): return 0, json.dumps({"state": w["issue"], "labels": []})
        if a[:2] == ("pr", "view"): return 0, json.dumps({"state": "OPEN", "headRefName": w[int(a[2])]["ref"], "body": w[int(a[2])]["body"]})
        if a[0] != "api": return 1, "no fake"
        path, _, q = a[1].partition("?")
        if m := re.fullmatch(r"repos/[^/]+/[^/]+/compare/([0-9a-f]{40})\.\.\.([0-9a-f]{40})", path):
            return (0, w["compare"] + "\n") if w["compare"] else (1, "HTTP 502")
        m = re.fullmatch(r"repos/[^/]+/[^/]+/pulls/(\d+)(/commits)?", path); pr = w[int(m[1])]
        if pr.get("fail") == (m[2] or "pull"): return 1, "HTTP 502"
        if m[2]:
            page = int(re.search(r"(?:^|&)page=(\d+)", q)[1])
            return 0, json.dumps([{"sha": s} for s in pr["shas"][:250]][(page - 1) * 100:page * 100])      # GitHub lists at most 250 commits of a PR
        return 0, json.dumps({"number": int(m[1]), "body": pr["body"], "commits": pr.get("count", len(pr["shas"])), "head": {"ref": pr["ref"], "sha": pr["head"]}, "base": {"ref": pr["base"]}})
    return gh
def record(d): R._resume_file(11, "stacked_on").write_text(json.dumps(d), encoding="utf-8")
def guard(w, sha=C, rec=None, nums=(11,)):
    record(rec or {"10": {"pr": 2988, "sha": P}}); R.gh = fake(w)
    return R.stack_refusal(list(nums), pr=3001, sha=sha)
real_gh = R.gh
# 1. rebuilt from main: free, and it takes the merge step
assert guard(world()) == "", "a rebuilt PR waits for nobody"
info = {"pr": 3001, "mergeable": "MERGEABLE", "verdict": "VERDICT: PASS", "sha": C, "test": "TEST: PASS"}
look = lambda n: dict(info)
R._STACK_CACHE.clear()
R._resume_file(11, "resume").unlink(missing_ok=True)
assert not R.pr_waits(11, look) and [c["number"] for c in R.open_pr_resumes([iss(11)], look)] == [11]
assert R._resume_file(11, "resume").read_text() == "merge"
R._resume_file(11, "resume").unlink()
# the real merge guard hands over the PR and its head
seen, keep = [], {k: getattr(R, k) for k in ("stack_refusal", "gh", "effective_labels", "with_patches", "REVIEW_OK", "ISSUE_LABELS")}
R.effective_labels = lambda *a, **k: ([], ""); R.with_patches = lambda pr, d, log=None: d; R.REVIEW_OK = lambda *a, **k: True; R.ISSUE_LABELS = lambda *a, **k: []
R.stack_refusal = lambda nums, **k: seen.append((nums, k)) or "stop here"
R.gh = lambda *a, **k: (0, json.dumps({"isDraft": False, "labels": [], "body": "Fixes #11", "files": [], "headRefName": "lane/11", "headRefOid": C}))
assert R.merge_block(3001, sha=C) == "stop here" and seen == [([11], {"pr": 3001, "sha": C})], seen
for k, v in keep.items(): setattr(R, k, v)
# 2. really stacked: it contains the recorded head, or only older commits of the parent PR (the record was rewritten with a newer head)
held = lambda **kw: guard(world(**kw))
for st in ("ahead", "identical", "behind"): assert "stacked on #10" in held(compare=st), st
assert "stacked on #10" in held(_3001={"shas": [OLD + "1", C]}), "an older parent commit would merge through the child"
# 3. a failed, cut or odd read keeps the hold
for why, kw in {"compare failed": {"compare": ""}, "child read failed": {"_3001": {"fail": "pull"}}, "parent read failed": {"_2988": {"fail": "pull"}},
                "child commits failed": {"_3001": {"fail": "/commits"}}, "parent commits failed": {"_2988": {"fail": "/commits"}},
                "parent list cut at 250": {"_2988": {"shas": [f"{i:040x}" for i in range(299)] + [P]}}, "child list short": {"_3001": {"count": 2}},
                "the child head moved": {"_3001": {"head": "d" * 40, "shas": [C, "d" * 40]}}, "the child's base is a branch": {"_3001": {"base": "lane/10"}},
                "the parent's base is a branch": {"_2988": {"base": "lane/9"}}, "not the PR of #10": {"_2988": {"ref": "lane/77"}}}.items():
    assert "stacked on #10" in held(**kw), why
    assert "free" not in R._resume_file(11, "stacked_on").read_text(), why
assert guard(world(_2988={"shas": [f"{i:040x}" for i in range(149)] + [P]})) == "", "a complete list of two pages is read whole"
assert "stacked on #10" in guard(world(), rec={"10": {"pr": 2988}}) and "stacked on #10" in guard(world(), rec={"10": "x"}), "an unreadable record holds"
record({"10": {"pr": 2988, "sha": P}}); assert "stacked on #10" in R.stack_refusal([11]), "no child PR given: as before"
# 4. per parent, and always live: the release is stored with the child head, and dropped when the same head turns out stacked
two = {"10": {"pr": 2988, "sha": P}, "12": {"pr": 2990, "sha": "b" * 40}}
w = world(); w[2990] = {"ref": "lane/12", "base": "main", "head": "b" * 40, "shas": [C, "b" * 40], "body": ""}
assert "stacked on #12" in guard(w, rec=two)
assert R.stacked_on(11)[10].get("free") == {"3001": C} and "free" not in R.stacked_on(11)[12]
assert guard(world()) == "" and R.stacked_on(11)[10]["free"] == {"3001": C}
R.gh = fake(world(compare="ahead"))
assert "stacked on #10" in R.stack_refusal([11], pr=3001, sha=C) and "free" not in R.stacked_on(11)[10], "a stored release never answers for the guard"
# a stored release does not cover a new head of the child
assert guard(world()) == ""
R._STACK_CACHE.clear()
assert not R.stack_waits(11, info)
R.gh = fake(world(compare="ahead", _3001={"head": "d" * 40, "shas": [C, "d" * 40]}))
assert R.stack_waits(11, {**info, "sha": "d" * 40}), "a new head is checked at once, not answered from the last minute"
R.gh = real_gh; record({"10": {"pr": 2988, "sha": P}})

# Acceptance 4: the status names why: ready issues blocked behind another issue are listed with the waiting blocker
bl = RH.blocked([iss(10, "in-progress"), iss(21, body="Blocked by: #20"), iss(20, "later", body="")], runner=R)
assert bl == {}, bl                                                               # 'later' blocker = done
hold(10); unhold(10)
bl = RH.blocked([iss(20, "in-progress"), iss(21, body="Blocked by: #20")], runner=R)
assert bl == {21: "blocked behind #20 (running)"}, bl
bl = RH.blocked([iss(20), iss(21, body="Blocked by: #20")], runner=R)
assert bl == {21: "blocked behind #20 (not started)"}, bl
# stall_counts lists them as holders, so the held notice (sos.held_tick) names them
import trust
acc = lambda i: {**i, "body": i["body"] + "\n## Acceptance\n1. x", "author": {"login": trust.OWNER}}
sc = R.stall_counts([acc(iss(20, "in-progress")), acc(iss(21, body="Blocked by: #20"))])
assert sc["held"].get(21) == "blocked behind #20 (running)", sc
import sos
msg = sos.held_message({21: "blocked behind #20 (running)"}, 30)
assert "#21: blocked behind #20" in msg
print("ok stack_blocked")
