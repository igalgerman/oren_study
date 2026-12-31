# #264: blocked issues with an open PR resume by themselves; ready-for-human only for a real owner QUESTION.
# python tools/runner/test_resume.py
import json, os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"   # #325: start_pregen never launches a real pregen.js under tests
from pathlib import Path
import re, trust   # #800: old fixtures have no author: default them to the owner (explicit authors still count; test_trust.py covers the real rules)
_login = trust.login
trust.login = lambda c: _login(c) or (("oren-study-bot" if re.match(r"\s*(OWNER ANSWER|ANSWERED)", c.get("body") or "") or "owner-answer:" in (c.get("body") or "") else "igalgerman") if isinstance(c, dict) else "")
import sys; sys.argv.append("--dry-run")
import repos; repos.GAME = ""   # #792: this suite is the one-repo mode (game_repo unset); two-repo cases: test_repos.py
import runner as r; r.FACTORY_MAX = 100   # #3766
import remote

# ---- pure: which step a resumed run starts at ----
assert r.resume_step("CONFLICTING", "VERDICT: PASS") == "resolve"          # dirty PR: resolve first, whatever the verdict
assert r.resume_step("MERGEABLE", "") == "review"                          # no VERDICT for the head
assert r.resume_step("MERGEABLE", "VERDICT: FIX a; b") == "fix"            # red
assert r.resume_step("MERGEABLE", "VERDICT: PASS") == "merge"
assert r.resume_step("UNKNOWN", "VERDICT: PASS-NOTES x") == "merge"
assert r.resume_step("MERGEABLE", "VERDICT: PURPLE blue or green? hold") == ""   # an owner question: never auto-resumed
print("ok resume_step")

# ---- pure: the VERDICT that belongs to the PR head (comments at/after the last commit) ----
cs = [{"body": "VERDICT: FIX old", "createdAt": "2026-11-26T10:00:00Z"},
      {"body": "review\nVERDICT: PASS", "createdAt": "2026-11-26T12:00:00Z"}]
assert r.head_verdict(cs, "2026-11-26T11:00:00Z") == "VERDICT: PASS"
assert r.head_verdict(cs, "2026-11-26T13:00:00Z") == ""                    # new commits after the review: review again
assert r.head_verdict(cs[:1], "2026-11-26T09:00:00Z") == "VERDICT: FIX old"
print("ok head_verdict")

# ---- auto_resume with fakes ----
def I(n, labels): return {"number": n, "labels": list(labels), "createdAt": "1", "body": "## Acceptance\n- x"}
B = ["blocked", "needs-orchestrator", "ready-for-agent", "core"]
def fakes(look):
    log = {"labels": [], "comments": [], "told": []}
    return log, dict(lookup=look, set_labels=lambda n, add=(), remove=(): log["labels"].append((n, tuple(add), tuple(remove))),
                     comment=lambda n, b: log["comments"].append((n, b)), tell=lambda t: log["told"].append(t))

issues = [I(185, B), I(186, B), I(192, B), I(137, ["blocked", "ready-for-human"]), I(5, ["blocked", "needs-orchestrator", "manual"]), I(6, ["ready-for-agent"])]
look = {185: {"pr": 251, "mergeable": "MERGEABLE", "verdict": ""},                 # resume-at-review
        186: {"pr": 253, "mergeable": "MERGEABLE", "verdict": "VERDICT: FIX add test"},   # resume-at-fix
        192: None,                                                                  # no open PR: stays blocked
        137: {"pr": 1, "mergeable": "MERGEABLE", "verdict": ""}, 5: {"pr": 2, "mergeable": "MERGEABLE", "verdict": ""}}
log, kw = fakes(look.get)
got = r.auto_resume(issues, **kw)
assert got == [(185, "review"), (186, "fix")], got
assert r.take_resume(185) == "review" and r.take_resume(185) == "" and r.take_resume(186) == "fix"
assert (185, ("ready-for-agent",), ("blocked", "needs-orchestrator")) in log["labels"], log["labels"]
assert all(n in (185, 186) for n, *_ in log["labels"])                           # owner question (137), manual (5), no PR (192): untouched
assert "blocked" not in issues[0]["labels"] and "needs-orchestrator" not in issues[0]["labels"]   # the same pass can start it
assert any("auto-resume 1/2" in b and "review" in b for n, b in log["comments"] if n == 185), log["comments"]
assert {i["number"] for i in r.select(issues, 5, 3)} == {6, 185, 186}
print("ok auto_resume review/fix")

# #1519: a batch member or a PR whose lane is another issue is never resumed through that issue; the lane issue is
for extra in ({"lane": 1485}, {"batch": True}):
    log, kw = fakes({1451: {"pr": 9, "mergeable": "MERGEABLE", "verdict": "", **extra}}.get)
    assert r.auto_resume([I(1451, B)], **kw) == [] and not log["labels"] and not log["comments"], (extra, log)
log, kw = fakes({1485: {"pr": 9, "mergeable": "MERGEABLE", "verdict": "", "lane": 1485}}.get)
assert r.auto_resume([I(1485, B)], **kw) == [(1485, "review")]
# the parked lane issue (blocked + manual) stays parked, and its members cannot start the PR either
log, kw = fakes({1485: {"pr": 9, "mergeable": "MERGEABLE", "verdict": "", "lane": 1485}, 1451: {"pr": 9, "mergeable": "MERGEABLE", "verdict": "", "lane": 1485}}.get)
assert r.auto_resume([I(1485, ["blocked", "manual"]), I(1451, B)], **kw) == [] and not log["labels"]
# resume_lookup: lane from the branch, batch from the issue's "In batch #N" comment
_s = (r.find_pr, r.gh)
r.find_pr = lambda n: 9
def _g(*a, **k):
    if a[:2] == ("pr", "view"): return 0, json.dumps({"number": 9, "state": "OPEN", "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": "x", "commits": [], "comments": [], "headRefName": "lane/1485"})
    return 0, json.dumps({"comments": [{"body": "In batch #1485"}]})
r.gh = _g
try: i2 = r.resume_lookup(1451)
finally: r.find_pr, r.gh = _s
assert i2["lane"] == 1485 and i2["batch"] is True, i2
print("ok #1519 batch members never auto-resumed")

# cap of 2: the third time it stays blocked + needs-orchestrator, one note to the orchestrator
for k in (2, 3):
    iss = [I(185, B)]
    log, kw = fakes(look.get)
    got = r.auto_resume(iss, **kw)
    if k == 2:
        assert got == [(185, "review")] and any("auto-resume 2/2" in b for _, b in log["comments"]), (got, log)
    else:
        assert got == [] and not log["labels"] and "blocked" in iss[0]["labels"], (got, log)
        assert any("185" in t for t in log["told"]) and any("needs-orchestrator" in b for _, b in log["comments"]), log
log, kw = fakes(look.get)
assert r.auto_resume([I(185, B)], **kw) == [] and not log["comments"] and not log["told"]   # said once, not every pass
print("ok auto_resume cap 2")

# ---- #5459: a task whose 'Blocked by' issue is open is left alone at review / merge ----
def BL(n, by): return {**I(n, B), "body": f"## Acceptance\n- x\n\nBlocked by: #{by}"}
rev_ = {"pr": 4627, "mergeable": "MERGEABLE", "verdict": "", "sha": "s1"}
mrg_ = {**rev_, "verdict": "VERDICT: PASS"}
_sv = (r.blocker_open, r.stack_refusal)
open_ = {4882}
r.blocker_open, r.stack_refusal = (lambda m: m in open_), (lambda ns, **k: "")     # stack_refusal (#5066) reads the parent PR on gh: here it is merged
try:
    for n, info in ((3913, rev_), (3914, mrg_)):
        for _ in range(3):                                       # more passes than AUTO_RESUMES: nothing is counted
            iss = [BL(n, 4882)]
            log, kw = fakes({n: info}.get)
            assert r.auto_resume(iss, **kw) == [] and log == {"labels": [], "comments": [], "told": []}, (n, log)
            assert iss[0]["labels"] == B and r.take_resume(n) == "", iss
    print("ok #5459 open blocker: review / merge stays blocked, nothing changed or counted")
    # the same rule as every start: a blocker that waits for the owner's merge OK, or that the task is stacked on, does not hold it
    held = {"pr": 1, "sha": "a"}
    for n, d, name, val in ((3915, 4882, "merge_ok_hold", held), (3916, 3916, "stacked_on", {"4882": held})):    # the run files of those two states
        (r.RUNS / str(d)).mkdir(parents=True, exist_ok=True); r._resume_file(d, name).write_text(json.dumps(val))
        log, kw = fakes({n: mrg_}.get)
        assert r.auto_resume([BL(n, 4882)], **kw) == [(n, "merge")], (name, log)
        r._resume_file(d, name).unlink(); r.take_resume(n); r.take_resume_verdict(n); r.take_resume_sha(n)
    print("ok #5459 covered blocker does not hold")
    # the blocker closed: the next pass resumes at the same step, as attempt 1
    open_.clear()
    for n, info, step in ((3913, rev_, "review"), (3914, mrg_, "merge")):
        log, kw = fakes({n: info}.get)
        assert r.auto_resume([BL(n, 4882)], **kw) == [(n, step)] and "auto-resume 1/2" in log["comments"][0][1], log
        r.take_resume(n); r.take_resume_verdict(n); r.take_resume_sha(n)
    print("ok #5459 blocker closed: resumed at the same step")
    # a fix or resolve run, and a red PR (#3492), still go although the blocker is open
    open_.add(4882)
    for n, info, step in ((3917, {**rev_, "verdict": "VERDICT: FIX add test"}, "fix"), (3918, {**mrg_, "mergeable": "CONFLICTING"}, "resolve"),
                          (3919, {**mrg_, "ci_red": ["tools"]}, "merge")):
        log, kw = fakes({n: info}.get)
        assert r.auto_resume([BL(n, 4882)], **kw) == [(n, step)], (n, log)
        r.take_resume(n); r.take_resume_verdict(n); r.take_resume_sha(n)
    print("ok #5459 fix / resolve / red PR resume with an open blocker")
finally: r.blocker_open, r.stack_refusal = _sv

# lookup from gh JSON (pure part)
pj = {"number": 251, "mergeable": "CONFLICTING", "headRefOid": "abc",
      "commits": [{"committedDate": "2026-11-26T10:00:00Z"}, {"committedDate": "2026-11-26T11:00:00Z"}],
      "comments": [{"body": "VERDICT: PASS", "createdAt": "2026-11-26T12:00:00Z"}]}
assert r.pr_resume_info(pj) == {"pr": 251, "mergeable": "CONFLICTING", "verdict": "VERDICT: PASS", "sha": "abc", "review": "VERDICT: PASS", "test": "", "ci_red": []}
print("ok pr_resume_info")

# #618: the tester's result for the head counts in the resume: TEST: FAIL after a PASS -> fix with the repro, never merge
pj2 = dict(pj, mergeable="MERGEABLE", comments=pj["comments"] + [{"body": "shots\nTEST: FAIL help -> read is silent", "createdAt": "2026-11-26T12:30:00Z"}])
_i = r.pr_resume_info(pj2)
assert _i["test"] == "TEST: FAIL help -> read is silent", _i
st, red = r.resume_of(_i)
assert st == "fix" and red.startswith("VERDICT: FIX") and "help -> read is silent" in red, (st, red)
assert r.resume_of(r.pr_resume_info(dict(pj2, comments=pj2["comments"] + [{"body": "TEST: PASS", "createdAt": "2026-11-26T13:00:00Z"}]))) == (st, red)
assert r.resume_of(r.pr_resume_info(dict(pj, mergeable="MERGEABLE"))) == ("merge", "VERDICT: PASS")   # no test yet: merge step, which runs the tester gate
old_fail = dict(pj, mergeable="MERGEABLE", comments=[{"body": "TEST: FAIL old head", "createdAt": "2026-11-26T09:00:00Z"}, *pj["comments"]])
from unittest.mock import patch
with patch.object(r, "mech_root", return_value=(None, "diff unavailable")):
    assert r.resume_of(r.pr_resume_info(old_fail))[0] == "fix"  # an unreadable older FAIL stands
print("ok #618 resume_of: TEST: FAIL for the head -> fix")

# #3494: a head that already has a review PASS in the review log is never reviewed again, even when its VERDICT comment is not found; a new head still is
import review_log
nov = {"pr": 3494, "mergeable": "MERGEABLE", "verdict": "", "sha": "head1", "review": "", "test": "", "ci_red": []}
assert r.resume_of(nov) == ("review", ""), r.resume_of(nov)                                     # no PASS logged: review as before
review_log.record(3494, "head1", "opus", "medium", "review", "fix", r.RUNS)
assert r.resume_of(nov)[0] == "review"                                                          # a FIX is not a PASS
review_log.record(3494, "head1", "opus", "medium", "review", "pass", r.RUNS)
_st, _v = r.resume_of(nov)
assert _st == "merge" and r.parse_verdict(_v)[0] == "pass" and "review log" in _v, (_st, _v)    # same head, already PASS: no new review (#3902: the verdict names the log)
assert r.resume_of({**nov, "sha": "head2"})[0] == "review"                                      # a new head (new commit) is still reviewed
assert r.resume_of({**nov, "pr": 3495})[0] == "review"                                          # another PR's PASS does not count
assert r.resume_of({**nov, "mergeable": "CONFLICTING"})[0] == "resolve"                         # a conflict still goes to resolve
assert r.resume_of({**nov, "verdict": "VERDICT: FIX a; b"})[0] == "fix"                         # an explicit red verdict still wins
print("ok #3494 no second review of a PASS head")

# ---- ready-for-human only for a real QUESTION ----
hum = [{"number": 137, "labels": [{"name": "blocked"}, {"name": "ready-for-human"}], "comments": [{"body": "Runner: merge conflicts not resolved after 2 rounds."}]},
       {"number": 140, "labels": [{"name": "blocked"}, {"name": "ready-for-human"}], "comments": [{"body": "QUESTION: blue or green?"}]},
       {"number": 141, "labels": [{"name": "blocked"}, {"name": "ready-for-human"}], "comments": [{"body": "Reviewer PURPLE question for the owner (hold, PR #9): x?"}]},
       {"number": 142, "labels": [{"name": "ready-for-human"}], "comments": []}]       # a hand task (not blocked): the owner's own
assert r.human_without_question(hum) == [137]
_saved = (r.gh, r.set_labels)
_lab = []
r.gh = lambda *a, **k: (0, json.dumps(hum)) if a[:2] == ("issue", "list") else (0, "")
r.set_labels = lambda n, add=(), remove=(): _lab.append((n, tuple(add), tuple(remove)))
try: assert r.migrate_human() == [137]
finally: r.gh, r.set_labels = _saved
assert _lab == [(137, ("needs-orchestrator",), ("ready-for-human",))], _lab
print("ok migrate ready-for-human without QUESTION")

# park_issue: a permission menu (no QUESTION on screen) goes to the orchestrator, a QUESTION to the owner
_saved = (r.gh, r.set_labels, r.issue_labels, r.tell_orchestrator)
_lab = []
r.gh = lambda *a, **k: (0, ""); r.issue_labels = lambda n: []; r.tell_orchestrator = lambda t: None
r.set_labels = lambda n, add=(), remove=(): _lab.append((n, tuple(add)))
try:
    r.park_issue(7, "issue-7", "Do you want to allow Bash(rm -rf x)?\n1. Yes\n2. No", 0)
    r.park_issue(8, "issue-8", "QUESTION: blue or green?", 0)
finally: r.gh, r.set_labels, r.issue_labels, r.tell_orchestrator = _saved
assert _lab == [(7, ("blocked", "needs-orchestrator")), (8, ("blocked", "ready-for-human"))], _lab
print("ok park_issue labels")

# ---- end to end: process() picks up the stored step ----
_names = ("gh", "run", "set_labels", "stat", "set_where", "issue_over", "tell_orchestrator", "find_pr", "branch_of", "agent",
          "ci_integrate", "remote_review", "remote_tester", "remote_fix", "remote_worker", "remote_task", "find_pr_merged", "deploy_main", "sync_main", "remove_worktree", "close_windows", "live_proof")
_saved = {k: getattr(r, k) for k in _names}
def e2e(n, step, verdicts, integ, where="remote", stored="", real_review=False, tests=None, sha="", prview=None, rest=None, on_fix=None):
    calls = {"agent": [], "cloud": [], "review": 0, "fix": 0, "worker": 0, "labels": [], "comments": [], "test": [], "fixtext": [], "ci": 0, "stat": [], "statx": []}
    ts = list(tests or [])
    __import__("shutil").rmtree(r.RUNS / "fixlock", ignore_errors=True)      # #5913: every run is its own world, all on PR 99
    r.remote_tester = lambda n, pr, level, *a, **k: calls["test"].append(level) or ("shots", ts.pop(0) if ts else "TEST: PASS")   # #618
    def _gh(*a, **k):
        if a[:2] == ("issue", "comment"): calls["comments"].append(a[3])
        if a[0] == "api" and ".head.sha" in a: return (0, "h" * 40) if rest else (1, "")      # #6748: the live head read (--jq): the rest PR's head, else no read knows one
        if rest and (a[0] == "api" or a[:2] == ("issue", "view")): return __import__("prfake").gh(rest)(*a, **k)      # #6217: the PR as it is NOW, for the real pre-check
        if a[:2] == ("pr", "view") and "state,isDraft,headRefOid,commits,comments" in a[-1]:
            return 0, json.dumps({"number": 99, "state": "OPEN", "headRefOid": "sha1", "comments": [], **(prview or {})})
        if prview and a[:2] == ("pr", "view"): return 0, json.dumps({k_: v_ for k_, v_ in prview.items() if k_ in a[a.index("--json") + 1].split(",")})
        return 0, "sha1"
    r.gh = _gh
    r.run = __import__("restfake").wrap(lambda cmd, *a, **k: (0, '{"comments": []}' if cmd[1:3] == ["issue", "view"] else ""))  # #4301: the RESULT-line issue read is answered
    r.stat = lambda n_, lane, ev, **k: (calls["stat"].append(ev), calls["statx"].append({"issue": n_, "event": ev, **k})); r.set_where = lambda *a: None
    r.issue_over = lambda n, since: False; r.tell_orchestrator = lambda t: None
    r.set_labels = lambda n, add=(), remove=(): calls["labels"].append((tuple(add), tuple(remove)))
    r.find_pr = lambda n: 99; r.branch_of = lambda n: f"lane/{n}"
    r.remote_worker = lambda *a, **k: calls.__setitem__("worker", calls["worker"] + 1) or "RESULT: DONE"
    vs = list(verdicts)
    if not real_review:
        r.remote_review = lambda *a, **k: (calls.__setitem__("review", calls["review"] + 1), (lambda v: (v, v.splitlines()[-1]))(vs.pop(0)))[1]
    r.remote_fix = lambda n, sess, text, *a, **k: calls["fixtext"].append(text) or calls.__setitem__("fix", calls["fix"] + 1) or (on_fix and on_fix()) or "RESULT: DONE"
    r.agent = lambda name, *a, **k: calls["agent"].append(name) or ("", "RESULT: STUCK cannot")
    r.remote_task = lambda n, text, *a, **k: calls["cloud"].append(text) or "RESULT: STUCK cannot"     # #289: a cloud lane resolves in the cloud
    ig = list(integ)
    r.ci_integrate = lambda *a, **k: calls.__setitem__("ci", calls["ci"] + 1) or ig.pop(0)
    r.find_pr_merged = lambda n, since=None: True; r.deploy_main = lambda log: "deployed"; r.sync_main = lambda log=None: ""
    r.remove_worktree = lambda *a, **k: None; r.close_windows = lambda n: None
    r.live_proof = lambda *a, **k: (False, "LIVE check FAILED (test: never the real site, never a retry wait, #1378)")   # was a real smoke call into oren2/ci
    r.set_resume(n, step, stored, sha)
    try: res = r.process({"number": n, "labels": ["core", "ready-for-agent"]}, where)
    finally:
        for k, v in _saved.items(): setattr(r, k, v)
    return res, calls

res, c = e2e(185, "review", ["VERDICT: PASS"], [(0, "")])
assert res.startswith("DONE") and c["worker"] == 0 and c["review"] == 1, (res, c)                  # resume-at-review: no new worker
res, c = e2e(186, "fix", ["VERDICT: PASS"], [(0, "")], stored="VERDICT: FIX add test")
assert res.startswith("DONE") and c["worker"] == 0 and c["fix"] == 1 and c["review"] == 1, (res, c)  # resume-at-fix: fix first, then review
for _n, _st in ((190, "VERDICT: FIX"), (191, "")):   # #2682: no review points for the head -> no fix round, the review starts
    res, c = e2e(_n, "fix", ["VERDICT: PASS"], [(0, "")], stored=_st)
    assert c["fix"] == 0 and c["review"] == 1, (res, c)
res, c = e2e(187, "merge", [], [(0, "")])
assert res.startswith("DONE") and c["worker"] == c["review"] == c["fix"] == 0, (res, c)
res, c = e2e(188, "resolve", [], [(2, "CONFLICTS\na.js"), (2, "CONFLICTS\na.js")], stored="VERDICT: PASS")
assert res.startswith("BLOCKED") and c["worker"] == c["review"] == 0 and len(c["cloud"]) == 1 and c["agent"] == [], (res, c)   # #289: no local resolve worker
assert not any("ready-for-human" in a for a, _ in c["labels"]) and any("needs-orchestrator" in a for a, _ in c["labels"]), c["labels"]   # never the owner
print("ok process resumes at review / fix / merge / resolve; conflicts -> needs-orchestrator")

# #618: review -> test -> merge for T2+; T1 skips it like T0 (#2481) (no TEST line = T2); T0 skips the tester; a tester FAIL goes back to the worker like a RED review
res, c = e2e(618, "review", ["TEST: T0\nVERDICT: PASS"], [(0, "")])
assert res.startswith("DONE") and c["test"] == [], (res, c)
res, c = e2e(619, "review", ["VERDICT: PASS"], [(0, "")])
assert res.startswith("DONE") and c["test"] == ["T2"], (res, c)
res, c = e2e(620, "review", ["TEST: T3\nVERDICT: PASS-NOTES name", "TEST: T3\nVERDICT: PASS"], [(0, "")],
             tests=["TEST: FAIL parent +10 min -> kid still locked", "TEST: PASS"])
assert res.startswith("DONE") and c["test"] == ["T3", "T3"] and c["fix"] == 1 and c["review"] == 2, (res, c)
assert "parent +10 min" in c["fixtext"][0] and "VERDICT: FIX" in c["fixtext"][0], c["fixtext"]
res, c = e2e(621, "review", ["TEST: T2\nVERDICT: PASS"] * 3, [(0, "")], tests=["TEST: FAIL a"] * 3)
assert res.startswith("BLOCKED") and c["fix"] == 2 and "still RED" in res, (res, c)                    # same #303 limit as a RED review
# #2481: a skipped tester (T0, T1) logs test_skip (not a tester run for usage_monitor); T2 logs test_pass
for nn, lv, ev in ((640, "T0", "test_skip"), (641, "T1", "test_skip"), (642, "T2", "test_pass")):
    res, c = e2e(nn, "review", [f"TEST: {lv}\nVERDICT: PASS"], [(0, "")])
    assert res.startswith("DONE") and ev in c["stat"] and ("test_pass" in c["stat"]) == (lv == "T2"), (lv, c["stat"])
    res, c = e2e(nn + 10, "merge", [], [(0, "")], stored=f"TEST: {lv}\nVERDICT: PASS")
    assert res.startswith("DONE") and ev in c["stat"] and ("test_pass" in c["stat"]) == (lv == "T2"), (lv, c["stat"], "auto-resume")
print("ok #618 review -> test -> merge; T0 skips; tester FAIL -> fix loop")

# #6645: a merge resume still uses the stored PASS when main alone advanced the head.
from unittest.mock import patch
before_head, after_head = "a" * 40, "b" * 40
prview = {"number": 99, "headRefOid": after_head, "mergeable": "MERGEABLE", "comments": []}
with patch.object(r, "tester_head_unchanged", side_effect=lambda old, new: (old, new) == (before_head, after_head)):
    res, c = e2e(6645, "merge", [], [(0, "")], stored="VERDICT: PASS", sha=before_head, prview=prview)
assert res.startswith("DONE") and c["test"] == ["T2"] and c["review"] == 0, (res, c)
assert not any("blocked" in add for add, _ in c["labels"]) and r._count(6645, "resumes") == 0, c


# #6529: a PURPLE hold on a task that gates its PR on the owner's answer goes on to the tester and the merge step (where the merge card waits for him); any other task parks before the tester
_il, _post, _diff = r.ISSUE_LABELS, __import__("owner_q").post, r.pr_diff
__import__("owner_q").post, r.pr_diff = (lambda *a, **k: "url"), (lambda *a, **k: "diff --git a/oren2/talents.js b/oren2/talents.js\n")
try:
    for lv in ("T2", "T3"):
        r.ISSUE_LABELS = lambda n, log=None: [r._MO.TASK_GATE]
        res, c = e2e(660, "review", [f"TEST: {lv}\nVERDICT: PURPLE האם למזג את PR #99? hold"], [(0, "")])
        assert c["test"] == [lv] and c["ci"] == 1 and "parked" not in c["stat"] and not any("blocked" in a for a, _ in c["labels"]), (res, c)
        r.ISSUE_LABELS = lambda n, log=None: []
        res, c = e2e(661, "review", [f"TEST: {lv}\nVERDICT: PURPLE האם למזג את PR #99? hold"], [])
        assert res.startswith("PARKED") and c["test"] == [] and c["ci"] == 0 and any("blocked" in a for a, _ in c["labels"]), (res, c)
finally: r.ISSUE_LABELS, __import__("owner_q").post, r.pr_diff = _il, _post, _diff
print("ok #6529 a gated PURPLE goes on to the tester and the merge step")

# #618 (review of PR #620): a blocked issue resumed at merge never reaches ci_integrate without a TEST: PASS for its head
res, c = e2e(622, "merge", ["TEST: T2\nVERDICT: PASS"], [(0, "")], tests=["TEST: FAIL skip does nothing", "TEST: PASS"])
assert res.startswith("DONE") and c["test"] == ["T2", "T2"] and c["fix"] == 1 and c["review"] == 1, (res, c)   # gate -> fix -> re-review -> test -> merge
assert "skip does nothing" in c["fixtext"][0], c["fixtext"]
res, c = e2e(623, "merge", ["TEST: T2\nVERDICT: PASS"] * 3, [(0, "")], tests=["TEST: FAIL a"] * 4)
assert res.startswith("BLOCKED") and c["ci"] == 0, (res, c)                        # never reached ci_integrate
# auto_resume after the tester FAILed: the head's TEST: FAIL -> resume at fix (not merge), with the repro as the red verdict
log, kw = fakes(lambda n: _i)
got = r.auto_resume([I(625, B)], **kw)
assert got == [(625, "fix")] and "help -> read is silent" in r.take_resume_verdict(625), got
r.take_resume(625)
print("ok #618 auto-resume at merge runs the tester gate; a head TEST: FAIL resumes at fix")

# review of #273: a dirty PR without a PASS is never merged unreviewed: fix + review run before ci_integrate
res, c = e2e(190, "resolve", ["VERDICT: PASS"], [(0, "")], stored="VERDICT: FIX add a test")
assert res.startswith("DONE") and c["fix"] == 1 and c["review"] == 1, (res, c)
res, c = e2e(191, "resolve", ["VERDICT: PASS"], [(0, "")], stored="")
assert res.startswith("DONE") and c["fix"] == 0 and c["review"] == 1, (res, c)                # no review yet: review first
res, c = e2e(193, "resolve", [], [(2, "CONFLICTS\na.js"), (0, "")], stored="VERDICT: PASS")
assert c["review"] == 0 and c["cloud"] and not c["agent"], (res, c)                              # PASS head: resolve in integrate (#289: in the cloud), no new review
print("ok resolve-resume reviews a head without a PASS before merging")

# #322: the cloud reviewer never starts (3 tries) -> blocked + needs-orchestrator with the real error, no local reviewer, PR kept
_rs, _sleep, _starts, _slept = r.remote.start, r.time.sleep, [], []
r.remote.start = lambda *a, **k: _starts.append(1) or {"ok": False, "error": "timeout of 15000ms exceeded"}
r.time.sleep = _slept.append
try: res, c = e2e(322, "review", [], [], real_review=True)
finally: r.remote.start, r.time.sleep = _rs, _sleep
assert res.startswith("BLOCKED") and "timeout of 15000ms exceeded" in res and len(_starts) == 3, (res, _starts)
assert _slept[:2] == [60, 300] and c["agent"] == [] and c["worker"] == 0, (_slept, c)        # no local reviewer window, nothing redone
assert any("needs-orchestrator" in a for a, _ in c["labels"]) and not any("ready-for-human" in a for a, _ in c["labels"]), c["labels"]
print("ok cloud reviewer start retried 60 s / 300 s, then needs-orchestrator")

# remote.status: only this run's PR (an older PR that says Fixes #n is not this run's)
def fake_run(cmd):
    if cmd[:3] == ["gh", "issue", "view"]:
        return 0, json.dumps({"comments": [{"body": "Runner: started (core lane, remote)", "createdAt": "2026-11-26T12:00:00Z"}]})
    if cmd[:3] == ["gh", "pr", "list"] and "--head" in cmd: return 0, "[]"
    if cmd[:3] == ["gh", "pr", "list"]:
        return 0, json.dumps([{"number": 238, "url": "u238", "isDraft": False, "body": "Fixes #192", "createdAt": "2026-11-26T12:30:00Z"},
                              {"number": 197, "url": "u197", "isDraft": False, "body": "Fixes #192", "createdAt": "2026-11-26T08:00:00Z"}][::-1])
    return 1, ""
import restfake
fake_run = restfake.wrap(fake_run)                                       # #2438: remote.py reads by REST
assert remote.status(192, run=fake_run, since="2026-11-26T12:00:00Z")["pr"]["number"] == 238
assert remote.status(192, run=fake_run)["pr"]["number"] == 238                    # CLI: the 'Runner: started' comment is the run start
print("ok remote.status ignores an earlier run's PR")

# #295: the pass never starts a second worker for an issue that already has an open PR (lane/n, claude/*, 'Fixes #n')
saved = r.remote.pr_for, r.remote.pr_where, r.gh
prs = {281: (286, "claude/github-issue-281-x")}                                   # #281 has a cloud worker's PR open
def fgh(*a, **k):
    if a[:2] == ("pr", "view"): return 0, json.dumps({"number": int(a[2]), "state": "OPEN", "mergeable": "MERGEABLE", "headRefOid": "h", "commits": [], "comments": []})
    return 0, ""
r.remote.pr_for, r.gh = (lambda n, run=None, state="open": prs.get(n, (None, None))), fgh
r.remote.pr_where = lambda n, run=None, state="open", repo=None: (*prs[n], r.REPO) if prs.get(n, (None,))[0] else (None, None, None)   # #792
try:
    chosen = [I(281, ["ready-for-agent", "pack"]), I(148, ["ready-for-agent", "pack"])]
    got = r.open_pr_resumes(chosen, r.resume_lookup)
finally: r.remote.pr_for, r.remote.pr_where, r.gh = saved
assert [c["number"] for c in got] == [281, 148], got                              # both run: 281 as a resume, 148 fresh
assert r.take_resume(281) == "review" and r.take_resume(148) == "", "open claude/* PR -> resume at review, no new worker"
look = {300: {"pr": 9, "mergeable": "MERGEABLE", "verdict": "VERDICT: PURPLE red or blue? hold"},
        301: {"pr": 8, "mergeable": "MERGEABLE", "verdict": "VERDICT: FIX add test"}, 302: {"pr": 7, "mergeable": "CONFLICTING", "verdict": ""}}
r.set_resume(303, "merge", "VERDICT: PASS")                                       # auto_resume already stored a step: kept as is
calls = []
got = r.open_pr_resumes([I(n, ["ready-for-agent"]) for n in (300, 301, 302, 303)], lambda n: calls.append(n) or look.get(n))
assert [c["number"] for c in got] == [301, 302, 303] and 303 not in calls, (got, calls)   # PURPLE owner question: not started at all
assert r.take_resume(301) == "fix" and r.take_resume_verdict(301) == "VERDICT: FIX add test"
assert r.take_resume(302) == "resolve" and r.take_resume(303) == "merge" and r.take_resume(300) == ""
print("ok #295 an open PR resumes, no second worker")

# ---- #843: one session per issue ----
import doublework as dw, time as _t
NOW = remote._epoch("2026-11-28T12:00:00Z")
ago = lambda h: _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(NOW - h * 3600))
assert dw.fresh_branch([("claude/github-issue-7-ab", ago(1))], 7, NOW, remote._epoch) == "claude/github-issue-7-ab"
assert dw.fresh_branch([("lane/7", ago(1))], 7, NOW, remote._epoch) == "lane/7"
assert dw.fresh_branch([("lane/7", ago(3))], 7, NOW, remote._epoch) == ""                 # older than 2 h: not fresh
assert dw.fresh_branch([("lane/70", ago(1)), ("claude/github-issue-77-x", ago(1))], 7, NOW, remote._epoch) == ""   # other issues
assert dw.closed_issues(f"FIXES #843 and closes {remote.REPO}#9; Refs #5; resolved: #6", remote.REPO) == [843, 9, 6]
assert r.pr_issues(f"fixes {remote.REPO}#12") == [12] and remote.fixes("Closes: #5", 5, remote.REPO)
C = lambda b, t: {"body": b, "createdAt": t}
STARTED_C = C("Runner: started (pack lane)", ago(0.1))
assert dw.live_session([STARTED_C], NOW, remote.current_run, remote.state_from, remote._epoch)
assert not dw.live_session([STARTED_C, C("RESULT: DONE x", ago(1))], NOW, remote.current_run, remote.state_from, remote._epoch)
assert not dw.live_session([C("Runner: started (x)", ago(5))], NOW, remote.current_run, remote.state_from, remote._epoch)   # dead long ago
# #2751: a refused start is not a live session; no comment for 20 min = stale; a comment within 20 min = live (no second worker)
mins = lambda m: _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime(NOW - m * 60))
dwl = lambda cs: dw.live_session(cs, NOW, remote.current_run, remote.state_from, remote._epoch)
assert not dwl([C("Runner: started (pack lane)", mins(5)), C("Runner: cloud start refused (usage limit); no local lane free, back in the queue.", mins(4))])
assert not dwl([C("Runner: started (pack lane)", mins(5)), C("Runner: cloud start refused (x); running locally instead.", mins(4))])
assert not dwl([C("Runner: started (pack lane)", mins(25))])                                   # silent 25 min: stale
assert dwl([C("Runner: started (pack lane)", mins(25)), C("STATUS: working", mins(10))])      # a comment 10 min ago: live
assert dwl([C("Runner: started (pack lane)", mins(15))])
# #2833: the dead-session requeue comment must not keep the issue held as live
assert not dwl([C("Runner: started (pack lane)", mins(50)), C("Runner: the cloud session https://x showed no sign of life for 45 min (no comment, commit, branch or status change); back in the queue.", mins(1))])
# #3523: the canary's own comment is no life sign; a merged run is over; a really live session still holds
assert not dwl([C("Runner: started (pack lane)", mins(30)), C("Canary run 2026-12-11 05:47 (x): append a line", mins(2))])
assert dwl([C("Runner: started (pack lane)", mins(30)), C("STATUS: working", mins(5)), C("Canary run 2026-12-11 05:47 (x)", mins(2))])
assert dwl([C("Runner: started (pack lane)", mins(2))])
assert not dw.live_session([C("Runner: started (pack lane)", mins(2))], NOW, remote.current_run, remote.state_from, remote._epoch, merged=True)
_pw = remote.pr_where
remote.pr_where = lambda n, run=None, state="open", repo=None, merged_since=None: (3526, "lane/653", remote.REPO) if state == "merged" and merged_since else (None, None, None)
_rest = remote.rest
remote.rest = lambda run, *a, **k: (0, json.dumps({"comments": [C("Runner: started (pack lane)", mins(2))]}))
try:
    assert not remote.live_session(653, None, NOW)
    remote.pr_where = lambda *a, **k: (None, None, None)
    assert remote.live_session(653, None, NOW)
finally: remote.pr_where, remote.rest = _pw, _rest
# fresh claude/* branch without a PR -> no start; a free issue starts; the skip is counted for the dashboard
probe = lambda n: {800: "branch claude/github-issue-800-x has a commit in the last 2 h"}.get(n, "")
recs = []; logs = []
got = r.hold_fresh([I(800, ["ready-for-agent"]), I(801, ["ready-for-agent"])], probe, logs.append, lambda n, w: recs.append((n, w)))
assert [c["number"] for c in got] == [801] and recs == [(800, "skipped start")] and "#800: not started" in logs[0], (got, recs, logs)
# the real probe: fresh branch via fake gh, an open PR / stored resume is never held
_bd, _ll, _rl, _op = remote.branch_dates, remote.live_session, r.resume_lookup, r.overlap_probe
r.overlap_probe = lambda n: ""   # #2881: no real gh
remote.branch_dates = lambda n, run=None: [(f"claude/github-issue-{n}-q", ago(0.5))] if n == 810 else []
remote.live_session = lambda n, run=None, now=None: n == 811
r.resume_lookup = lambda n: {"pr": 1} if n == 812 else None
try:
    assert "claude/github-issue-810-q" in r.fresh_probe(810, NOW) and "cloud session" in r.fresh_probe(811, NOW)
    assert r.fresh_probe(812, NOW) == "" and r.fresh_probe(813, NOW) == ""
finally: remote.branch_dates, remote.live_session, r.resume_lookup, r.overlap_probe = _bd, _ll, _rl, _op
# two open PRs for one issue: the PASS (or else the older) is kept, the other drafted with one comment, nothing closed
def P(n, created, verdict="", draft=False, body=None):
    return {"number": n, "isDraft": draft, "createdAt": created, "body": body or f"Fixes #{n % 100 + 600}", "commits": [{"committedDate": "2026-11-28T09:00:00Z"}],
            "comments": [{"body": verdict, "createdAt": "2026-11-28T10:00:00Z"}] if verdict else []}
drafted, said = [], []
prs = [P(1701, "2026-11-28T08:00:00Z", body="Fixes #843"), P(1702, "2026-11-28T09:00:00Z", "VERDICT: PASS", body=f"closes {remote.REPO}#843"),
       P(1703, "2026-11-28T09:30:00Z", body="Fixes #900"), P(1704, "2026-11-28T09:40:00Z", body="Refs #843")]
recs.clear()
got = r.dedupe_prs(prs, drafted.append, lambda k, b: said.append((k, b)), lambda n, w: recs.append((n, w)))
assert got == [(1701, 1702)] and drafted == [1701] and len(said) == 1 and "#1702" in said[0][1] and "Nothing is closed" in said[0][1], (got, drafted, said)
assert recs == [(1701, "drafted PR")]
drafted.clear(); said.clear()
got = r.dedupe_prs([P(1710, "2026-11-28T09:00:00Z", body="Fixes #5"), P(1711, "2026-11-28T08:00:00Z", body="fixes #5")], drafted.append, lambda k, b: said.append(k), lambda n, w: None)
assert got == [(1710, 1711)] and drafted == [1710], got                    # no PASS: the older one stays
assert r.dedupe_prs([P(1712, "2026-11-28T09:00:00Z", body="Fixes #6", draft=True), P(1713, "2026-11-28T10:00:00Z", body="Fixes #6")], drafted.append, lambda *a: None, lambda *a: None) == [(1713, 1712)]
# dashboard number
_runs = r.RUNS; dw.log_double(_runs, 800, "skipped start"); dw.log_double(_runs, 801, "drafted PR", ts=_t.time() - 90000)
assert dw.count_24h(_runs) == 1
print("ok #843 one session per issue: fresh branch/live session hold, two PRs -> one kept, double work counted")
# ---- #1167: a refused head-of-queue issue never takes a lane ----
iss1167 = lambda n: I(n, ["ready-for-agent", "pack"])
GV1167 = {"stop": False, "lanes": 1}
got = r.pass_choice([iss1167(1072), iss1167(1073)], 0, 1, GV1167, 0, lambda n: False, lambda n: "remote", refuse=lambda n: n == 1072)
assert [c["number"] for c, _ in got] == [1073], got
got = r.pass_choice([iss1167(1072), iss1167(1073)], 0, 1, GV1167, 0, lambda n: n == 1072, lambda n: "remote")
assert [c["number"] for c, _ in got] == [1073], got
assert r.pass_choice([iss1167(1072)], 0, 1, GV1167, 0, lambda n: False, lambda n: "remote", refuse=lambda n: True) == []
# silent cloud session: reported once
told = []; r.RUNS = r.RUNS
import tempfile, pathlib as _pl
_old = r.RUNS; r.RUNS = _pl.Path(tempfile.mkdtemp())
try:
    assert r.stale_session_note(1072, "a cloud session works on it", told.append) is True
    assert r.stale_session_note(1072, "a cloud session works on it", told.append) is False and len(told) == 1
    assert r.stale_session_note(5, "branch lane/5 has a commit", told.append) is False
finally: r.RUNS = _old
print("ok #1167 refused head-of-queue issue dropped before lanes fill; stale cloud session reported once")

# ---- #278 polish: head_verdict by sha, merge resume checks the stored sha ----
cs2 = [{"body": "head abc1234\nVERDICT: PASS", "createdAt": "2026-11-26T10:00:00Z"}]
assert r.head_verdict(cs2, "2026-11-26T11:00:00Z", "abc1234deadbeef") == "VERDICT: PASS"   # sha matches, time is older: still the head's
assert r.head_verdict(cs2, "2026-11-26T09:00:00Z", "fff9999deadbeef") == ""                # another head: no review
assert r.resume_sha_ok("", "x") and r.resume_sha_ok("a", "a") and not r.resume_sha_ok("a", "b")
r.set_resume(278, "merge", "", "aaa"); assert r.take_resume_sha(278) == "aaa" and r.take_resume_sha(278) == ""; r.take_resume(278); r.take_resume_verdict(278)
# review of #1307: the #264 auto_resume path stores the head sha too (a moved head is never merged unchecked)
log, kw = fakes({278: {"pr": 1307, "mergeable": "MERGEABLE", "verdict": "VERDICT: PASS", "sha": "abc1234"}}.get)
assert r.auto_resume([I(278, B)], **kw) == [(278, "merge")]
assert r.take_resume_sha(278) == "abc1234" and r.take_resume(278) == "merge"; r.take_resume_verdict(278)
print("ok #278 polish")

# ---- #1467: a resume at 'fix' reads the PR's newer verdict; a fix never goes out without a FIX / TEST: FAIL line ----
assert r.fix_resume("", {"verdict": "VERDICT: PASS-NOTES polish a; b"}) == ("merge", "VERDICT: PASS-NOTES polish a; b", "polish a; b")   # BLUE: merge, notes posted once
assert r.fix_resume("VERDICT: FIX old", {"verdict": "VERDICT: PASS"}) == ("merge", "VERDICT: PASS", "")
assert r.fix_resume("", {"verdict": "VERDICT: FIX add test"}) == ("fix", "VERDICT: FIX add test", "")                                  # still FIX: stays at fix
assert r.fix_resume("VERDICT: FIX x", {"verdict": ""}) == ("fix", "VERDICT: FIX x", "")                                                # stored red, no newer review
assert r.fix_resume("TEST: FAIL repro", {}) == ("fix", "TEST: FAIL repro", "")
assert r.fix_resume("", {}) == ("review", "", "") and r.fix_resume("see the last VERDICT", {"verdict": ""}) == ("review", "", "")      # nothing to fix: re-review
print("ok #1467 fix_resume")

# e2e (review of PR #1493): stored fix + old sha, the PR's NEW head carries PASS-NOTES -> merge, no fix, no review, notes posted once
_pp = []
_saved_pp = r.post_polish
r.post_polish = lambda n, lane, pr, notes: _pp.append(notes)
_pj = {"number": 99, "mergeable": "MERGEABLE", "headRefOid": "newsha",
       "commits": [{"committedDate": "2026-11-26T10:00:00Z"}],
       "comments": [{"body": "TEST: T0\nVERDICT: PASS-NOTES a; b", "createdAt": "2026-11-26T12:00:00Z"}]}
def _e2e_1467():
    res, c = e2e(1467, "fix", [], [(0, "")], stored="VERDICT: FIX old", sha="oldsha", prview=_pj)
    return res, c
try: res, c = _e2e_1467()
finally: r.post_polish = _saved_pp
assert res.startswith("DONE") and c["fix"] == 0 and c["review"] == 0 and c["worker"] == 0 and c["ci"] == 1, (res, c)
assert _pp == ["a; b"], _pp
assert not any("head moved" in b for b in c["comments"]), c["comments"]
print("ok #1467 e2e resume-at-fix with PASS-NOTES on a moved head")

# ---- #6217: a resume on a stored pre-check bounce runs the pre-check again on the PR as it is now, never a fix round on the old text ----
_BOUNCE = r.precheck.verdict_text(["the PR body has no `Fixes #6217` line"])
assert r.fix_resume(_BOUNCE, {"verdict": _BOUNCE}) == ("review", "", "") and r.fix_resume(_BOUNCE, {}) == ("review", "", "")
assert r.fix_resume(_BOUNCE, {"verdict": "VERDICT: PASS"})[0] == "merge"
assert r.fix_resume(_BOUNCE, {"verdict": "VERDICT: FIX add test"}) == ("fix", "VERDICT: FIX add test", "")      # a real review FIX on the head wins over the stored bounce
assert r.fix_resume("TEST: FAIL repro", {"verdict": ""})[0] == "fix"
def _bounced(n, body, verdicts, stored=_BOUNCE, test=True, on_fix=None):
    """a run that resumes at `fix`: the PR's own comment holds the stored verdict, its body is `body` now; the real pre-check reads it"""
    rest = {"body": body, "labels": [], "files": [{"path": p_, "additions": 1, "deletions": 0} for p_ in ("tools/a.py", "tools/test_a.py")[:1 + test]], "state": "OPEN", "mergeable": "MERGEABLE",
            "statusCheckRollup": [{"name": "tools", "status": "COMPLETED", "conclusion": "SUCCESS"}]}
    pj = {"number": 99, "mergeable": "MERGEABLE", "headRefOid": "h" * 40, "commits": [{"committedDate": "2026-11-26T10:00:00Z"}],
          "comments": [{"body": stored, "createdAt": "2026-11-26T12:00:00Z"}]}
    runs, r.RUNS = r.RUNS, Path(__import__("tempfile").mkdtemp(prefix="runs-6217-"))      # the same PR and head in every case: its review log must not leak into the next
    try: return e2e(n, "fix", verdicts, [(0, "")], stored=stored, sha="h" * 40, prview=pj, rest=rest, on_fix=on_fix and (lambda: on_fix(rest)))
    finally: r.RUNS = runs
# the body was corrected after the bounce: the pre-check passes, the review starts, no fix round
res, c = _bounced(6217, "Fixes o/r#6217", ["TEST: T0\nVERDICT: PASS"])
assert res.startswith("DONE") and (c["worker"], c["fix"], c["review"]) == (0, 0, 1) and "precheck_fix" not in c["stat"], (res, c)
# still failing, for another reason now: the fix round gets the fresh text
def _repair(rest): rest["body"] += "."; rest["files"].append({"path": "tools/test_a.py", "additions": 1, "deletions": 0})      # the worker adds the missing test
_OLD = r.precheck.verdict_text(["an old point that is gone"])
res, c = _bounced(6218, "Fixes o/r#6218", ["TEST: T0\nVERDICT: PASS"], stored=_OLD, test=False, on_fix=_repair)
assert res.startswith("DONE") and (c["fix"], c["review"]) == (1, 1) and c["stat"].count("precheck_fix") == 1, (res, c)
assert "no test in the PR" in c["fixtext"][0] and "old point" not in c["fixtext"][0], c["fixtext"]
# #2026: the runner marks the bounce and the head, so F6 counts only what a reviewer sent back
assert [(e.get("bounce"), e.get("head")) for e in c["statx"] if e["event"] == "review_fix"] == [(True, "h" * 40)], c["statx"]
assert r.causes.review_counts(c["statx"])[1] == [], c["statx"]
# ... and it is no review round: every real FIX round is still there after it
_fixes = [f"VERDICT: FIX add the test {k}" for k in range(r.FIX_ROUNDS)]
res, c = _bounced(6219, "Fixes o/r#6219", [*_fixes, "TEST: T0\nVERDICT: PASS"], test=False, on_fix=_repair)
assert res.startswith("DONE") and c["fix"] == r.FIX_ROUNDS + 1 and c["review"] == r.FIX_ROUNDS + 1, (res, c)
# a real review FIX and a tester FAIL still go straight to the fix round, also when the pre-check would pass
for _n, _st in ((6220, "VERDICT: FIX add test"), (6221, r.resume_of({"verdict": "VERDICT: PASS", "test": "TEST: FAIL help is silent"})[1])):      # the text a resume really stores
    res, c = _bounced(_n, f"Fixes o/r#{_n}", ["TEST: T0\nVERDICT: PASS"], stored=_st, on_fix=lambda rest: rest.update(body=rest["body"] + "."))
    assert res.startswith("DONE") and (c["fix"], c["review"]) == (1, 1) and ("add test" if _n == 6220 else "help is silent") in c["fixtext"][0] and "precheck_fix" not in c["stat"], (_n, res, c)
    _f = [e for e in c["statx"] if e["event"] == "review_fix"]      # #2026: a real review FIX counts, a tester FAIL does not
    assert len(_f) == 1 and not _f[0].get("bounce") and len(r.causes.review_counts(c["statx"])[1]) == (1 if _n == 6220 else 0), (_n, _f)
print("ok #6217 a resume on a pre-check bounce runs the pre-check again")

# ---- #1209: after a PC reboot an in-progress issue with an open lane PR and no live run is picked up again at the right step ----
def orph(issues, look, live=(), locked=(), seen=None, now=1000.0, where=lambda n: "remote"):
    q, lg, told = [], [], []
    got = r.orphan_resumes(issues, set(live), look.get, q.append, lg.append, {} if seen is None else seen, now,
                           locked=lambda n: n in locked, where=where, tell=told.append)
    return got, q, lg, told
IP = ["in-progress", "pack"]
rev = {"pr": 833, "mergeable": "MERGEABLE", "verdict": "VERDICT: PASS", "sha": "aaa1111"}          # review PASS, green CI: the reboot came before the tester -> merge step
look = {833: rev, 838: {"pr": 838, "mergeable": "MERGEABLE", "verdict": ""}, 840: {"pr": 840, "mergeable": "MERGEABLE", "verdict": "VERDICT: FIX a"},
        841: {"pr": 841, "mergeable": "CONFLICTING", "verdict": "VERDICT: PASS"}}
issues = [I(833, IP), I(838, IP), I(840, IP), I(841, IP), I(842, IP), I(850, ["ready-for-agent", "pack"])]
seen = {}
got, q, lg, told = orph(issues, look, seen=seen, now=1000.0)
assert got == [] and not q, "first sight: only noted (a run may be between two steps), nothing queued yet"
got, q, lg, told = orph(issues, look, seen=seen, now=1000.0 + 301)
assert got == [(833, "merge"), (838, "review"), (840, "fix"), (841, "resolve")], got              # the right step for each head; 842 has no PR: left alone; 850 is only ready
assert [c["number"] for c in q] == [833, 838, 840, 841], q                                        # queued to the lanes poller: no new worker, no new label, before the next pass picks new work
assert r.take_resume(833) == "merge" and r.take_resume(838) == "review" and r.take_resume(840) == "fix" and r.take_resume(841) == "resolve"
assert len(lg) == 4 and all("#1209" in l and "no live run" in l for l in lg) and "#833" in lg[0] and "merge" in lg[0], lg   # the watchdog log names each one
assert not told and seen == {}, seen                                                            # picked ones leave the seen list; 842 (no PR) is never noted
# a live run is never resumed: the lanes poller holds it, a run-<n> window, or a runner lock
for kw in ({"live": [833]}, {"locked": [833]}):
    seen = {"833": 1.0}
    got, q, lg, _ = orph([I(833, IP)], look, seen=seen, now=1000.0, **kw)
    assert got == [] and not q and not lg and "833" not in seen, (kw, got, seen)
# hand work, a local run (recover handles it), a draft/no PR, a batch member, another lane's PR, an owner question: untouched
for it, lk, wh in ((I(833, IP + ["manual"]), look, None), (I(833, IP), look, lambda n: "local"), (I(833, IP), {833: None}, None),
                   (I(833, IP), {833: {**rev, "batch": True}}, None), (I(833, IP), {833: {**rev, "lane": 12}}, None),
                   (I(833, IP), {833: {**rev, "verdict": "VERDICT: PURPLE q? hold"}}, None)):
    got, q, *_ = orph([it], lk, seen={"833": 1.0}, now=1000.0, **({"where": wh} if wh else {}))
    assert got == [] and not q, (it, lk)
# at most 3 pickups per issue at a step that starts a model, then it stays with the orchestrator (told once)
all_told = []
for k in range(5):
    got, q, lg, told = orph([I(900, IP)], {900: {**rev, "verdict": ""}}, seen={"900": 1.0}, now=1000.0)
    all_told += told
    if k < 3: assert got == [(900, "review")], k
    else: assert got == [] and not q, k
assert len(all_told) == 1 and "#900" in all_told[0], all_told
# #6555: a merge step that only waited (main held) uses no pickup, and a PR that used them all still goes on to the merge (#6457 / #6498 waited 2 hours)
for k in range(5):
    got, q, lg, told = orph([I(901, IP)], {901: rev}, seen={"901": 1.0}, now=1000.0)
    assert got == [(901, "merge")] and not told, (k, got, told)
got, q, lg, told = orph([I(900, IP)], {900: rev}, seen={"900": 1.0}, now=1000.0)
assert got == [(900, "merge")] and not told, "capped at review earlier, passed since: the merge is not held back"
# #6555: a runner process that died leaves its issue lock with a dead pid. A local run is put back in line (ready-for-agent) within 15 minutes;
# a live run, a cloud run (no lock of a dead process here, or the cloud worker may still work) is not touched
def dead_run(n, where="local", dead=True, seen=None, now=1000.0, locked=(), live=()):
    freed, q, lg = [], [], []
    got = r.orphan_resumes([I(n, IP)], set(live), {}.get, q.append, lg.append, {} if seen is None else seen, now, locked=lambda k: k in locked,
                           where=lambda k: where, dead=lambda k: dead, free=freed.append)
    return freed, got, q, lg
seen = {}
assert dead_run(950, seen=seen)[0] == [] and "950" in seen, "first sight: only noted"
freed, got, q, lg = dead_run(950, seen=seen, now=1000.0 + 301)
assert freed == [950] and not got and not q and "#950" in lg[0] and "dead" in lg[0] and "950" not in seen, (freed, lg)
assert r.ORPHAN_GRACE_S + 2 * 120 <= 15 * 60, "seen twice by a step that runs every 2 minutes"
for kw in ({"dead": False}, {"where": "remote"}, {"locked": [950]}, {"live": [950]}):
    assert dead_run(950, seen={"950": 1.0}, **kw)[0] == [], kw
# the real lock: dead pid = dead process; a live pid and no lock file are not
_lk, r.RUNS = r.RUNS, Path(__import__("tempfile").mkdtemp(prefix="runs-6555-"))
try:
    assert not r.dead_run(960), "no lock file: nothing proves a runner died (a cloud session has none)"
    (r.RUNS / "issue-960.lock").write_text("999999999\n\n0", encoding="utf-8"); assert r.dead_run(960)
    with r.FileLock("issue-961"): assert not r.dead_run(961)
    moved = []
    _sl, r.set_labels = r.set_labels, lambda n, add=(), remove=(): moved.append((n, list(add), list(remove))) or True
    try: r.free_dead_run(960)
    finally: r.set_labels = _sl
    assert moved == [(960, ["ready-for-agent"], ["in-progress"])] and not (r.RUNS / "issue-960.lock").exists(), moved
finally: r.RUNS = _lk
_rs = (Path(__file__).resolve().parent / "runner.py").read_text(encoding="utf-8")
assert 'i["number"] not in handed' in _rs, "the stuck rule skips an orphan queued to the poller (#1209)"
print("ok #1209 orphan in-progress resumed at its step")
src = (Path(__file__).resolve().parent / "watchdog.py").read_text(encoding="utf-8")
assert 'step("orphan_tick", orphan_tick' in src and "R.orphan_resumes(" in src, "the watchdog runs it every tick, and logs"
