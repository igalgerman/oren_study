# Tests for conflicts (#262: a green/approved PR that conflicts with main gets a resolve run by itself): python3 tools/runner/test_conflicts.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"   # #325: start_pregen never launches a real pregen.js under tests
import re, trust   # #800: old fixtures have no author: default them to the owner (explicit authors still count; test_trust.py covers the real rules)
_login = trust.login
trust.login = lambda c: _login(c) or (("oren-study-bot" if re.match(r"\s*(OWNER ANSWER|ANSWERED)", c.get("body") or "") or "owner-answer:" in (c.get("body") or "") else "igalgerman") if isinstance(c, dict) else "")
import json
from pathlib import Path
import conflicts as C

def pr(num, branch, mergeable="CONFLICTING", auto=False, head="a1", body="", comments=()):
    return {"number": num, "headRefName": branch, "mergeable": mergeable, "mergeStateStatus": "DIRTY" if mergeable == "CONFLICTING" else "CLEAN",
            "autoMergeRequest": {"mergeMethod": "SQUASH"} if auto else None, "headRefOid": head, "body": body,
            "comments": [{"body": c} for c in comments]}

# which issue a PR belongs to: lane/<n>, or the body's Fixes/Closes #n (cloud claude/* heads, #246)
assert C.issue_of(pr(1, "lane/221")) == 221
assert C.issue_of(pr(1, "claude/github-issue-238-x", body="Summary\n\nFixes #238\n")) == 238
assert C.issue_of(pr(1, "claude/x", body="no link")) is None

# dirty = GitHub says CONFLICTING (or merge state DIRTY); UNKNOWN is not dirty
assert C.is_dirty(pr(1, "lane/1")) and not C.is_dirty(pr(1, "lane/1", "MERGEABLE")) and not C.is_dirty(pr(1, "lane/1", "UNKNOWN"))
assert C.is_dirty({"mergeable": "UNKNOWN", "mergeStateStatus": "DIRTY"})

# eligible = auto-merge set, or a review PASS (stats of the local run, or a cloud reviewer's PR comment)
assert C.eligible(pr(1, "lane/5", auto=True), set())
assert C.eligible(pr(1, "lane/5"), {5})
assert C.eligible(pr(1, "lane/5", comments=["looks good\n\nVERDICT: PASS"]), set())
assert C.eligible(pr(1, "lane/5", comments=["VERDICT: PASS-NOTES a; b"]), set())
assert not C.eligible(pr(1, "lane/5", comments=["VERDICT: FIX tests"]), set())
assert not C.eligible(pr(1, "lane/5", comments=["VERDICT: PASS", "VERDICT: FIX again"]), set())   # the last verdict counts
assert not C.eligible(pr(1, "lane/5"), set())
print("ok helpers")

# 1. dirty + auto-merge -> a resolve run starts (round 1), lane/* AND claude/* heads
st = {}
acts = C.decide([pr(10, "lane/221", auto=True), pr(11, "claude/abc", auto=True, body="Fixes #238")], busy=set(), passed=set(), state=st)
assert [(a["do"], a["pr"], a["n"], a["branch"], a["round"]) for a in acts] == [("start", 10, 221, "lane/221", 1), ("start", 11, 238, "claude/abc", 1)], acts
assert st["10"]["rounds"] == 1 and st["10"]["head"] == "a1"
print("ok dirty+auto -> resolve")

# 2. dirty without PASS or auto-merge -> nothing
st = {}
assert C.decide([pr(10, "lane/221")], set(), set(), st) == [] and st == {}
print("ok dirty without PASS/auto -> nothing")

# 3. clean -> nothing (and a resolved PR's record is dropped)
st = {"10": {"n": 221, "rounds": 1, "head": "a1"}}
assert C.decide([pr(10, "lane/221", "MERGEABLE", auto=True)], set(), set(), st) == [] and st == {}
st = {"10": {"n": 221, "rounds": 1, "head": "a1"}}
assert C.decide([pr(10, "lane/221", "UNKNOWN", auto=True)], set(), set(), st) == [] and "10" in st   # GitHub still computing: keep the record
print("ok clean -> nothing")

# 4. one resolve run per PR at a time: its resolve window, or the issue's own run (it resolves inside its flow), is live -> wait
st = {}
assert C.decide([pr(10, "lane/221", auto=True)], busy={221}, passed=set(), state=st) == [] and st == {}
print("ok one at a time")

# 5. round 1 ended, still dirty, head unchanged -> round 2; round 2 failed too -> orchestrator, once
st = {}
C.decide([pr(10, "lane/221", auto=True)], set(), set(), st)
a2 = C.decide([pr(10, "lane/221", auto=True)], set(), set(), st)
assert [(a["do"], a["round"]) for a in a2] == [("start", 2)], a2
a3 = C.decide([pr(10, "lane/221", auto=True)], set(), set(), st)
assert [(a["do"], a["pr"], a["n"]) for a in a3] == [("escalate", 10, 221)], a3
assert C.decide([pr(10, "lane/221", auto=True)], set(), set(), st) == []           # told once, not every tick
print("ok second failure -> orchestrator")

# 6. the resolve pushed (head moved) but main moved again -> it worked; count starts over
st = {"10": {"n": 221, "rounds": 2, "head": "a1"}}
a = C.decide([pr(10, "lane/221", auto=True, head="b2")], set(), set(), st)
assert [(x["do"], x["round"]) for x in a] == [("start", 1)] and st["10"]["head"] == "b2", a
# a PR without an issue link cannot get a worktree: skipped
assert C.decide([pr(12, "claude/x", auto=True)], set(), set(), {}) == []
print("ok head moved -> new count")

# busy issues from the live windows: run-<n>, resolve-<n>, issue-<n>-resolve<k>
ts = [{"name": "run-221", "state": "live"}, {"name": "resolve-238", "state": "live"}, {"name": "issue-240-resolve2", "state": "live"},
      {"name": "resolve-9", "state": "finished"}, {"name": "issue-7", "state": "live"}]
assert C.busy(ts) == {221, 238, 240}, C.busy(ts)
print("ok busy")

T0 = 1_000_000
# tick with fakes: starts, escalates with needs-orchestrator (never ready-for-human), writes the dashboard count, keeps state on disk
calls = []
def gh(*a):
    calls.append(a)
    if a[:2] == ("pr", "list"): return 0, json.dumps(PRS)
    return 0, ""
started, told = [], []
path = Path(os.environ["RUNNER_RUNS"]) / "conflicts.json"
PRS = [pr(10, "lane/221", auto=True), pr(20, "lane/300")]
C.tick(set(), lambda nums: set(), gh=gh, start=lambda a: started.append((a["n"], a["pr"], a["round"])) or True, say=told.append, path=path, now=T0)
assert started == [(221, 10, 1)], started
C.tick(set(), lambda nums: set(), gh=gh, start=lambda a: started.append((a["n"], a["pr"], a["round"])) or True, say=told.append, path=path, now=T0 + 60)
assert started == [(221, 10, 1)], started                                     # #289: round 1 (cloud) still running
assert json.loads((path.parent / "pr_conflicts.json").read_text()) == [10, 20]       # dashboard: every open PR with conflicts
for k in (1, 2): C.tick(set(), lambda nums: set(), gh=gh, start=lambda a: started.append((a["n"], a["pr"], a["round"])) or True, say=told.append, path=path, now=T0 + k * (C.RESOLVE_WAIT_MIN + 1) * 60)
assert started == [(221, 10, 1), (221, 10, 2)], started
edits = [c for c in calls if c[:2] == ("issue", "edit")]
assert edits and "needs-orchestrator" in edits[0] and "blocked" in edits[0] and "ready-for-human" not in " ".join(edits[0]), edits
assert any(c[:2] == ("issue", "comment") and c[2] == "221" for c in calls)
assert len(told) == 1 and "#10" in told[0] and "#221" in told[0], told
# a start that fails (hc run error) is not counted as a round
path.unlink(); started.clear()
C.tick(set(), lambda nums: set(), gh=gh, start=lambda a: False, say=told.append, path=path)
assert json.loads(path.read_text()) == {}, path.read_text()
# a gh error does nothing and keeps the old count
assert C.tick(set(), lambda nums: set(), gh=lambda *a: (1, "boom"), start=lambda a: True, say=told.append, path=path) == []
print("ok tick")

# dashboard line
import dashboard
assert "PRs with conflicts: 2" in dashboard.conflicts_line([10, 20]) and dashboard.conflicts_line([]) == "PRs with conflicts: 0"
print("ok dashboard")

# #5430 (was #3496 a): a held PR (owner-merge / no-automerge, no auto-merge set) with a review PASS gets its first resolve run at once, no person acting
def lab(p, *names): return {**p, "labels": [{"name": n} for n in names]}
for _l in ("owner-merge", "no-automerge"):
    st, sk = {}, {}
    assert [(a["do"], a["n"], a["round"]) for a in C.decide([lab(pr(30, "lane/330", comments=["VERDICT: PASS"]), _l)], set(), set(), st, now=5, skips=sk)] == [("start", 330, 1)] and not sk, sk
sk = {}; assert C.decide([lab(pr(30, "lane/330"), "owner-merge")], set(), set(), {}, skips=sk) == [] and "no review PASS" in sk["30"], sk      # not reviewed: still nothing
assert [a["do"] for a in C.decide([lab(pr(30, "lane/330", auto=True), "owner-merge")], set(), set(), {})] == ["start"]   # auto-merge set (owner OK given): it must merge
assert [a["do"] for a in C.decide([lab(pr(30, "lane/330", comments=["VERDICT: PASS"]), "tier-2")], set(), set(), {})] == ["start"]
print("ok #5430 held PR gets a resolve run on the first tick")

# #5430: then at most one run per 3 hours, through the real tick (state on disk)
class Held:
    """A held PR 31 driven through C.tick; .step(minutes, ...) -> [(do, round)] of that tick."""
    def __init__(self): self.d = Path(tempfile.mkdtemp()); self.said = []
    def step(self, minute, head, mergeable="CONFLICTING", start=lambda a: True, repo="", labels=("owner-merge",)):
        p = lab(pr(31, "lane/331", mergeable, comments=["VERDICT: PASS"], head=head), *labels)
        acts = C.tick(set(), lambda ns: set(), lambda *a: (0, ""), start, self.said.append, self.d / "conflicts.json", now=3_000_000 + minute * 60,
                      read_prs=lambda: [] if repo else [p], game=repo or None, read_game=(lambda: [p]) if repo else None)
        return [(a["do"], a["round"]) for a in acts]
    def skip(self): return json.loads((self.d / "conflict_skips.json").read_text()).get("31", "")
h = Held()
assert h.step(0, "h1") == [("start", 1)]
assert h.step(20, "h2", "MERGEABLE") == [] and h.step(100, "h2", "MERGEABLE") == []      # resolved; a clean reading after 60 min keeps the record
assert h.step(110, "h2") == [] and h.skip() == C.SKIP_HELD_WAIT and "3 hours" in h.skip(), h.skip()   # main moved again
assert h.step(179, "h2") == []
assert h.step(181, "h2") == [("start", 1)] and h.skip() == ""
assert h.step(200, "h3", "MERGEABLE") == [] and h.step(362, "h3", "MERGEABLE") == [] and json.loads((h.d / "conflicts.json").read_text()) == {}   # clean after 3 hours: record dropped
h = Held(); assert h.step(0, "h1", labels=()) == [("start", 1)] and h.step(59, "h2", labels=()) == [] and h.step(61, "h2", labels=()) == [("start", 1)]   # no label: 60 min as before
print("ok #5430 held PR: one run per 3 hours")

# #5430: a held PR whose head does not move after two rounds is escalated once
h = Held()
assert [h.step(m, "h1") for m in (0, 60, 181, 362, 543, 900)] == [[("start", 1)], [], [("start", 2)], [("escalate", 2)], [], []]
assert len(h.said) == 1 and "#31" in h.said[0], h.said
print("ok #5430 held PR: two failed rounds escalate once")

# #5430: a head the owner answered no / not now (or one carried from it) gets no run; a later head that is no carry does
import merge_ok as MOK, owner_q as OQ
def sha(c): return c * 40
MOK.note_answer(31, sha("a"), "לא עכשיו"); MOK.note_answer(31, sha("d"), "no"); MOK.note_answer(31, sha("f"), "yes")   # as the console and mech_update write them: the main state, for a GAME PR too
assert MOK.carry(31, sha("a"), sha("b")) and MOK.carry(31, sha("b"), sha("c"))      # mech_update records these after a clean merge of main
assert MOK.carry(31, sha("d"), sha("f"))                                            # declined, carried, then answered yes: the newer answer counts
for _repo in ("", "owner/game"):                       # the same answers hold for an INFRA and a GAME PR
    _key = "game:31" if _repo else "31"
    for _h in "abcd":
        h = Held(); assert h.step(0, sha(_h), repo=_repo) == [], (_repo, _h)
        assert json.loads((h.d / "conflict_skips.json").read_text()) == {_key: C.SKIP_DECLINED} and "no" in C.SKIP_DECLINED, (_repo, _h)
    for _h in "ef":
        assert Held().step(0, sha(_h), repo=_repo) == [("start", 1)], (_repo, _h)
print("ok #5430 the owner's no / not now stands")

# (b) cooldown: a PR resolved less than COOLDOWN_MIN ago is not resolved again after main moved, unless auto-merge is set (it is about to merge)
st = {}; T0 = 2_000_000
assert len(C.decide([pr(40, "lane/340", comments=["VERDICT: PASS"])], set(), set(), st, now=T0)) == 1
c = C.COOLDOWN_MIN * 60
assert C.decide([pr(40, "lane/340", comments=["VERDICT: PASS"], head="b2")], set(), set(), st, now=T0 + 50 * 60) == []   # pushed, main moved again, 50 min later: wait
assert C.decide([pr(40, "lane/340", "MERGEABLE", comments=["VERDICT: PASS"], head="b2")], set(), set(), st, now=T0 + 51 * 60) == [] and "40" in st   # resolved: the record stays through the cooldown
assert [a["round"] for a in C.decide([pr(40, "lane/340", auto=True, head="b3")], set(), set(), st, now=T0 + 52 * 60)] == [1]   # auto-merge set: no cooldown
st = {"40": {"n": 340, "rounds": 1, "head": "a1", "told": False, "at": T0}}
assert len(C.decide([pr(40, "lane/340", comments=["VERDICT: PASS"], head="b2")], set(), set(), st, now=T0 + c + 1)) == 1   # cooldown over
st = {"40": {"n": 340, "rounds": 1, "head": "a1", "told": False, "at": T0}}
C.decide([pr(40, "lane/340", "MERGEABLE")], set(), set(), st, now=T0 + c + 1)
assert st == {}                                                                   # clean after the cooldown: record dropped
print("ok cooldown")
print("ALL OK")

# #289: the resolve run is a CLOUD session on the PR branch (no local worker): the watchdog launches it without waiting
import watchdog as W
calls = []
ok = W.resolve_start({"n": 221, "pr": 10, "round": 2, "branch": "claude/x-221"}, launch=lambda n, task, cwd, name=None, **k: calls.append((n, task, name)) or {"ok": True})
assert ok and calls[0][0] == 221 and calls[0][2] == "resolve-221", calls
task = calls[0][1]
assert "claude/x-221" in task and "merge" in task and "RESULT: DONE" in task and "#221" in task and "never force-push" in task.lower(), task
assert "C:/" not in task and "worktree" not in task.lower(), task          # a cloud session has no PC paths
assert not W.resolve_start({"n": 5, "pr": 1, "round": 1, "branch": "lane/5"}, launch=lambda *a, **k: {"ok": False, "error": "403"})
# #3808: a launch that fails hands its reason back (conflicts.tick writes the one line, tested below)
_a = {"n": 7, "pr": 3, "round": 1, "branch": "lane/7"}
assert not W.resolve_start(_a, launch=lambda *a, **k: {"ok": False, "error": "LIMIT: 5 starts per hour"}) and _a["why"] == "LIMIT: 5 starts per hour", _a
assert not hasattr(W, "resolve_cmd")                                       # no local `runner.py --resolve-pr` window any more
assert W.FINISHED_RE.match("resolve-221")          # the short-lived launch terminal is removed like the others
print("ok watchdog cloud resolve")

# #289: a cloud resolve round has no live window to wait on: the round counts as running for RESOLVE_WAIT_MIN (same head)
st = {}
T0 = 1_000_000
assert [a["round"] for a in C.decide([pr(10, "lane/221", auto=True)], set(), set(), st, now=T0)] == [1] and st["10"]["at"] == T0
assert C.decide([pr(10, "lane/221", auto=True)], set(), set(), st, now=T0 + 10 * 60) == []            # the session is still working
a2 = C.decide([pr(10, "lane/221", auto=True)], set(), set(), st, now=T0 + (C.RESOLVE_WAIT_MIN + 1) * 60)
assert [(a["do"], a["round"]) for a in a2] == [("start", 2)], a2                                      # still dirty, same head -> round 2
print("ok cloud round wait")

# two failed rounds inside the runner's own flow also go to the orchestrator, never to the owner (owner rule)
import inspect, runner as R
assert "ready-for-human" not in inspect.getsource(R.process), "process() must not park conflicts for the owner"
assert "--resolve-pr" in inspect.getsource(R.main) and "remote_resolve_prompt" in inspect.getsource(R.resolve_pr)
print("ok never ready-for-human")

# ---- #1376: a conflicting GAME PR gets its resolve run on its own repo and branch
GAME_REPO = "owner/game"
def gpr(num, branch, *a, **k): return {**pr(num, branch, *a, **k), "repo": GAME_REPO}
# the issue of a GAME PR: lane/<n>, or the FULL ref in its body (a bare #n there is a GAME number)
assert C.issue_of(pr(1, "claude/x", body="Closes owner/infra#1376")) == 1376 and C.issue_of(pr(1, "claude/x", body="Fixes #7")) == 7
# a GAME PR 5 and an INFRA PR 5 are two PRs: own state key, the action names the repo
st = {}
acts = C.decide([pr(5, "lane/50", auto=True), gpr(5, "lane/60", auto=True)], busy=set(), passed=set(), state=st)
assert [(a["pr"], a["n"], a["repo"]) for a in acts] == [(5, 50, ""), (5, 60, GAME_REPO)], acts
assert set(st) == {"5", "game:5"} and st["game:5"]["n"] == 60, st
st2 = {"5": {"n": 50, "rounds": 1, "head": "a1"}, "game:5": {"n": 60, "rounds": 1, "head": "a1"}}
C.decide([pr(5, "lane/50", "MERGEABLE", auto=True), gpr(5, "lane/60", "MERGEABLE", auto=True)], set(), set(), st2)
assert st2 == {}, "resolved / closed PRs drop their records, both repos"
st3 = {"game:5": {"n": 60, "rounds": 1, "head": "a1"}}
C.decide([pr(5, "lane/50", "MERGEABLE")], set(), set(), st3)
assert st3 == {}, "a closed GAME PR record is not kept alive by an INFRA PR with the same number"
# tick: the GAME PRs are listed in the GAME repo (through in_repo), a failing GAME list leaves INFRA alone
import contextlib
cur = [""]
@contextlib.contextmanager
def fake_in_repo(r):
    cur[0] = r
    try: yield
    finally: cur[0] = ""
def gh2(*a):
    if a[:2] == ("pr", "list"):
        if cur[0] == GAME_REPO: return 0, json.dumps([{k: v for k, v in gpr(5, "lane/60", auto=True).items() if k != "repo"}])
        return 0, json.dumps([{k: v for k, v in pr(6, "lane/61", auto=True).items()}])
    return 0, ""
import tempfile
path = Path(tempfile.mkdtemp()) / "conflicts.json"
got = []
acts = C.tick(set(), lambda nums: set(), gh=gh2, start=lambda a: got.append(a) or True, say=lambda t: None, path=path, game=GAME_REPO, in_repo=fake_in_repo)
assert [(a["pr"], a["repo"]) for a in acts] == [(6, ""), (5, GAME_REPO)] and got == acts, acts
assert json.loads((path.parent / "pr_conflicts.json").read_text()) == [5, 6]            # the dashboard counts both repos
assert set(json.loads(path.read_text())) == {"6", "game:5"}
# no game given = as before (INFRA only)
path.unlink(); got.clear()
assert [a["pr"] for a in C.tick(set(), lambda nums: set(), gh=gh2, start=lambda a: True, say=lambda t: None, path=path)] == [6]
# the GAME list fails: the INFRA PR still gets its run
def gh3(*a):
    if a[:2] == ("pr", "list") and cur[0] == GAME_REPO: return 1, "no access"
    return gh2(*a)
path.unlink()
assert [a["pr"] for a in C.tick(set(), lambda nums: set(), gh=gh3, start=lambda a: True, say=lambda t: None, path=path, game=GAME_REPO, in_repo=fake_in_repo)] == [6]
# a start that fails for a GAME PR does not count the round (its own key)
path.unlink()
C.tick(set(), lambda nums: set(), gh=gh2, start=lambda a: a["repo"] == "", say=lambda t: None, path=path, game=GAME_REPO, in_repo=fake_in_repo)
assert set(json.loads(path.read_text())) == {"6"}, path.read_text()
# the escalation of a GAME PR names its repo; the issue stays the INFRA issue
told, calls = [], []
(path.parent / "conflict_refused.json").unlink(missing_ok=True)      # #3807: the refusal above is a record of its own; this case starts clean
now = 10_000_000
path.write_text(json.dumps({"game:5": {"n": 60, "rounds": 2, "head": "a1", "told": False, "at": 0}}))
C.tick(set(), lambda nums: set(), gh=lambda *a: calls.append(a) or gh2(*a), start=lambda a: True, say=told.append, path=path, now=now, game=GAME_REPO, in_repo=fake_in_repo)
assert any(c[:3] == ("issue", "edit", "60") for c in calls) and told and GAME_REPO in told[0] and "#60" in told[0], (calls, told)
print("ok #1376 GAME PRs: listed, own state, own repo in the action")

# the watchdog starts the GAME PR's resolve in the GAME checkout, naming the GAME repo; the report goes to the INFRA issue
import remote as _remote, repos as _repos
_g0, _cfg0 = _repos.GAME, R.CFG
_repos.GAME = GAME_REPO; R.CFG = {**R.CFG, "main_checkout": "/m/infra", "game_checkout": "/m/game"}
_remote.CFG = R.CFG; _isdir = _remote.os.path.isdir; _remote.os.path.isdir = lambda p: True
try:
    calls = []
    R.run = lambda *a, **k: (1, "HTTP 404")      # #6890: a game prompt reads the task through run: no real gh
    assert W.resolve_start({"n": 60, "pr": 5, "round": 1, "branch": "lane/60", "repo": GAME_REPO}, launch=lambda n, task, cwd, name=None, **k: calls.append((n, task, cwd, name)) or {"ok": True})
    n_, task, cwd, name = calls[0]
    assert cwd == "/m/game" and name == "resolve-60", calls
    assert f"repo {GAME_REPO}" in task and "lane/60" in task and f"repos/{GAME_REPO}/issues/<PR>/comments" in task and f"gh issue comment 60 --repo {R.REPO}" not in task, task
    assert "build_talents.py" in task and "oren2/index.html" in task                    # the rebuild runs in the GAME tree it starts in
    calls.clear()
    assert W.resolve_start({"n": 61, "pr": 6, "round": 1, "branch": "lane/61", "repo": ""}, launch=lambda n, task, cwd, name=None, **k: calls.append((n, task, cwd)) or {"ok": True})
    assert calls[0][2] == "/m/infra" and f"in repo {R.REPO}" in calls[0][1] and GAME_REPO not in calls[0][1], calls    # INFRA unchanged
    _remote.os.path.isdir = lambda p: False                                              # no GAME checkout: no start, no crash
    assert not W.resolve_start({"n": 60, "pr": 5, "round": 1, "branch": "lane/60", "repo": GAME_REPO}, launch=lambda *a, **k: calls.append("started") or {"ok": True}) and "started" not in calls
finally:
    _repos.GAME, R.CFG, _remote.os.path.isdir = _g0, _cfg0, _isdir; _remote.CFG = _cfg0
assert "game=" in inspect.getsource(W.conflicts_tick) and "read_game" in inspect.getsource(W.conflicts_tick)
print("ok #1376 watchdog resolve in the GAME checkout")

# #3808: a dirty PR that gets no resolve run says why, once per change of reason
sk = {}
C.decide([pr(7, "claude/github-issue-7-x", body="Fixes #7", comments=["VERDICT: FIX too big"])], set(), set(), {}, now=1000, skips=sk)
assert "no review PASS" in sk["7"] and "FIX" in sk["7"], sk
sk = {}
C.decide([pr(8, "lane/8", comments=["VERDICT: PASS"])], set(), {8}, {"8": {"n": 8, "rounds": 1, "head": "a1", "told": False, "at": 1000}}, now=1500, skips=sk)
assert "less than" in sk["8"], sk
sk = {}; C.decide([pr(9, "claude/x", body="none", auto=True)], set(), set(), {}, now=1, skips=sk); assert "no issue number" in sk["9"], sk
sk = {}; acts = C.decide([pr(10, "lane/10", comments=["VERDICT: PASS"])], set(), {10}, {}, now=1, skips=sk); assert acts and not sk   # started: no skip line
_d = Path(tempfile.mkdtemp()); notes = []
_prs = [pr(7, "claude/github-issue-7-x", body="Fixes #7", comments=["VERDICT: FIX too big"])]
for _ in range(2): C.tick(set(), lambda ns: set(), lambda *a: "", lambda a: True, lambda t: None, _d / "conflicts.json", now=1000, read_prs=lambda: _prs, note=notes.append)
assert len(notes) == 1 and "PR 7" in notes[0] and "no resolve run" in notes[0], notes          # one line, not one per tick
assert json.loads((_d / "conflict_skips.json").read_text())["7"]
print("ok #3808 skipped dirty PR names its reason")

# #3808 (reopen): a pre-check is no review: it neither hides an earlier PASS nor counts as one
PRE = "TEST: T1\nVERDICT: FIX pre-check (no review was started): the PR conflicts with main: merge origin/main"
assert [a["do"] for a in C.decide([pr(60, "lane/60", comments=["VERDICT: PASS-NOTES x", PRE])], set(), set(), {})] == ["start"]
assert C.decide([pr(60, "lane/60", comments=[PRE])], set(), set(), {}) == []
assert C.decide([pr(60, "lane/60", comments=["VERDICT: PASS", "VERDICT: FIX a real finding", PRE])], set(), set(), {}) == []
print("ok #3808 pre-check is no verdict")

# #3808 (reopen): a refused resolve run (run cap) is named with the reason: one line and one message, not one per tick
_d = Path(tempfile.mkdtemp()); notes, said, tried = [], [], []
def refuse(a): tried.append(a["pr"]); a["why"] = "LIMIT: #70: 6 model starts (limit 6)"; return False
def run(prs): C.tick(set(), lambda ns: set(), lambda *a: (0, ""), refuse, said.append, _d / "conflicts.json", now=1000, read_prs=lambda: prs, note=notes.append)
_dirty = [pr(70, "lane/70", auto=True)]
run(_dirty); run(_dirty)
run([pr(70, "lane/70", "UNKNOWN", auto=True)]); run(_dirty)          # GitHub recomputes after every main merge: still the same refusal
assert tried == [70], tried                                          # #3807: asked ONCE; the same refusal is not asked again while PR head and main stay the same
assert len(notes) == 1 and "PR 70" in notes[0] and "6 model starts (limit 6)" in notes[0], notes
assert len(said) == 1 and "#70" in said[0] and "6 model starts (limit 6)" in said[0], said
assert json.loads((_d / "conflicts.json").read_text()) == {}         # a refused start is no round
print("ok #3808 refused resolve run named once")

# #3807: a refused resolve run is not retried until the PR head, main or the refusal reason changes
_d = Path(tempfile.mkdtemp()); notes, said, tried, why_now, MAIN = [], [], [], ["LIMIT: 6 model starts (limit 6)"], ["m1"]
def refuse2(a): tried.append((a["pr"], a["round"])); a["why"] = why_now[0]; return False
def run2(prs): C.tick(set(), lambda ns: set(), lambda *a: (0, ""), refuse2, said.append, _d / "conflicts.json", now=1000, read_prs=lambda: prs, note=notes.append, main=lambda: MAIN[0])
run2([pr(72, "lane/72", auto=True, head="h1")]); assert tried == [(72, 1)]
for _ in range(3): run2([pr(72, "lane/72", auto=True, head="h1")])                      # watchdog ticks, nothing changed
assert tried == [(72, 1)], tried                                                      # not asked again
assert len(said) == 1 and "model starts (limit 6)" in said[0] and len(notes) == 1, (said, notes)   # the refusal text is told once, and logged once
assert "model starts (limit 6)" in json.loads((_d / "conflict_skips.json").read_text())["72"]      # and stays visible while it is held back
MAIN[0] = "m2"; run2([pr(72, "lane/72", auto=True, head="h1")]); assert len(tried) == 2, tried     # main moved: asked again
assert len(said) == 1 and len(notes) == 1, (said, notes)                                             # same reason: no new message
run2([pr(72, "lane/72", auto=True, head="h1")]); assert len(tried) == 2                              # held again for the new main
run2([pr(72, "lane/72", auto=True, head="h2")]); assert len(tried) == 3, tried                       # the PR head moved: asked again
why_now[0] = "no GAME checkout"; MAIN[0] = "m3"; run2([pr(72, "lane/72", auto=True, head="h2")])    # asked again, a DIFFERENT reason: told again
assert len(tried) == 4 and len(said) == 2 and "no GAME checkout" in said[1] and "no GAME checkout" in notes[-1], (tried, said, notes)
# the PR that merged or was fixed drops its record: a new conflict later is asked at once
ok_now = [True]; tried.clear()
def maybe(a): tried.append(a["pr"]); return ok_now[0]
def run3(prs): return C.tick(set(), lambda ns: set(), lambda *a: (0, ""), maybe, said.append, _d / "conflicts.json", now=1000, read_prs=lambda: prs, note=notes.append, main=lambda: MAIN[0])
run3([pr(72, "lane/72", "MERGEABLE", auto=True, head="h2")]); assert not json.loads((_d / "conflict_refused.json").read_text()), "a clean PR leaves no refusal record"
run3([pr(72, "lane/72", auto=True, head="h2")]); assert tried == [72], tried
# no main sha known (unreadable): the PR head alone decides
_d = Path(tempfile.mkdtemp()); tried.clear(); ok_now[0] = False
def run4(prs): C.tick(set(), lambda ns: set(), lambda *a: (0, ""), maybe, said.append, _d / "conflicts.json", now=1000, read_prs=lambda: prs, note=notes.append)
run4([pr(73, "lane/73", auto=True, head="h1")]); run4([pr(73, "lane/73", auto=True, head="h1")]); assert tried == [73], tried
run4([pr(73, "lane/73", auto=True, head="h2")]); assert tried == [73, 73], tried
print("ok #3807 refused resolve run is not retried until head, main or reason changes")

# the watchdog hands the launch error to that line and writes no line of its own per tick
_logged, _told = [], []
_old = (W.log, W.tell, W._pl_read, _remote.launch, W.R.RUNS)
W.log = lambda m, *a, **k: _logged.append(str(m)); W.tell = lambda t, *a, **k: _told.append(t)
W.R.RUNS = Path(tempfile.mkdtemp())
_remote.launch = lambda *a, **k: {"ok": False, "error": "LIMIT: #71: 6 model starts (limit 6)"}
W._pl_read = lambda f: (0, json.dumps([{**pr(71, "lane/71", auto=True), "files": []}]))
_g0 = _repos.GAME; _repos.GAME = ""
try:
    W.conflicts_tick([]); W.conflicts_tick([])
finally:
    W.log, W.tell, W._pl_read, _remote.launch, W.R.RUNS = _old; _repos.GAME = _g0
assert len(_logged) == 1 and "PR 71" in _logged[0] and "LIMIT: #71" in _logged[0], _logged
assert len(_told) == 1, _told
print("ok #3808 watchdog: one refusal line")

# #3808 (reopen 2): a claude/* PR with no Fixes line maps to its issue (the real PR 4453 head), lane/<n>-<k> too, as find_pr does
assert C.issue_of(pr(4453, "claude/github-issue-4343-pljl96", body="Refs #4343")) == 4343
assert C.issue_of(pr(1, "lane/61-2")) == 61 and C.issue_of(pr(3983, "lane/3954-console", body="Part of #3954")) is None
assert [(a["do"], a["n"]) for a in C.decide([pr(4453, "claude/github-issue-4343-pljl96", comments=["VERDICT: PASS"])], set(), set(), {})] == [("start", 4343)]
print("ok #3808 claude/github-issue-<n> head maps with no Fixes line")

# a PR that cannot be mapped raises ONE alarm; an older skip-file line without the alarm does not swallow it
_d = Path(tempfile.mkdtemp()); notes, said, acts = [], [], []
(_d / "conflict_skips.json").write_text(json.dumps({"3983": "no issue number (head is not lane/<n>, no Fixes #n in the body)"}))
def run(prs, find=None): C.tick(set(), lambda ns: set(), lambda *a: (0, ""), lambda a: acts.append(a) or True, said.append, _d / "conflicts.json", now=1000, read_prs=lambda: prs, note=notes.append, find=find)
_lost = [pr(3983, "lane/3954-console", body="Part of #3954")]
run(_lost); run(_lost); run([pr(3983, "lane/3954-console", "UNKNOWN")]); run(_lost)
assert len(said) == 1 and "PR #3983" in said[0] and "lane/3954-console" in said[0] and "rchestrator" in said[0] and not acts, said
print("ok #3808 unmappable PR: one alarm")

# a claude/* head that names no issue: find (the runner's PR lookup) confirms an issue the body mentions
_d = Path(tempfile.mkdtemp()); said.clear(); acts.clear(); asked = []
_other = [pr(80, "claude/abc", auto=True, body="Part of #5, Refs #81")]
def find(n): asked.append(n); return (80, "claude/abc") if n == 81 else (None, None)
run(_other, find)
assert [(a["pr"], a["n"]) for a in acts] == [(80, 81)] and asked == [81] and not said, (acts, asked, said)
import remote as _rm
def refused(n): raise _rm.ReadRefused("GitHub read refused: budget")
_d = Path(tempfile.mkdtemp()); acts.clear(); run(_other, refused)
assert not acts and not said and "refused" in json.loads((_d / "conflict_skips.json").read_text())["80"], said   # unknown is not absent: no alarm
print("ok #3808 claude/* head mapped by the PR lookup")

# #4816: a lane/<n>-<word> head (the real PR 3983 head) is mapped by the PR lookup too, the head's own number first
_d = Path(tempfile.mkdtemp()); said.clear(); acts.clear(); asked.clear()
def find2(n): asked.append(n); return (3983, "lane/3954-console") if n == 3954 else (None, None)
run([pr(3983, "lane/3954-console", auto=True)], find2)
assert [(a["pr"], a["n"]) for a in acts] == [(3983, 3954)] and asked == [3954] and not said, (acts, asked, said)
# a dirty PR that waits for the owner's merge-OK says so, not "no issue number" (and raises no alarm)
_d = Path(tempfile.mkdtemp()); said.clear(); acts.clear()
for _l in ("owner-merge", "no-automerge"):
    sk = {}; assert C.decide([lab(pr(3983, "lane/3954-console"), _l)], set(), set(), {}, skips=sk) == [] and sk == {"3983": "waits for the owner's merge-OK"}, sk
run([lab(pr(3983, "lane/3954-console"), "owner-merge")])
assert not said and json.loads((_d / "conflict_skips.json").read_text()) == {"3983": "waits for the owner's merge-OK"}, said
print("ok #4816 lane/<n>-<word> head mapped; owner wait named before no issue")

# the watchdog passes the runner's lookup (remote.pr_where, the find_pr rule) to the tick
_old = (W.log, W.tell, W._pl_read, _remote.launch, _remote.pr_where, W.R.RUNS)
_gh0 = W.R.gh; W.R.gh = lambda *a, **k: (0, "{}")      # #5196: a mentioned number is read first (issue or PR?)
_launched = []
W.log = W.tell = lambda *a, **k: None; W.R.RUNS = Path(tempfile.mkdtemp())
_remote.launch = lambda n, *a, **k: _launched.append(n) or {"ok": False, "error": "x"}
_remote.pr_where = lambda n, run=None, **k: (80, "claude/abc", W.R.REPO) if n == 81 else (None, None, None)
W._pl_read = lambda f: (0, json.dumps([{**_other[0], "files": []}]))
_g0 = _repos.GAME; _repos.GAME = ""
try:
    W.conflicts_tick([])
finally:
    W.log, W.tell, W._pl_read, _remote.launch, _remote.pr_where, W.R.RUNS = _old; _repos.GAME = _g0; W.R.gh = _gh0
assert _launched == [81], _launched
print("ok #3808 watchdog maps with the runner's lookup")
_doc = (Path(__file__).resolve().parents[2] / "docs" / "agents" / "flow-runner.md").read_text(encoding="utf-8")
assert "claude/github-issue-<n>-*" in _doc and "remote.pr_where" in _doc and "maps to none is told to the orchestrator once" in _doc

# #4218: a resolve run refused on round 2 leaves no "running" or cooldown record: the next pass asks again
_d = Path(tempfile.mkdtemp()); tried, said, notes = [], [], []
def _ref(a): tried.append(a["round"]); a["why"] = "LIMIT: x"; return False
_p = [pr(74, "lane/74", auto=True, head="h1")]
def _run5(now, start): C.tick(set(), lambda ns: set(), lambda *a: (0, ""), start, said.append, _d / "conflicts.json", now=now, read_prs=lambda: _p, note=notes.append, main=lambda: "m1")
_run5(1000, lambda a: tried.append(a["round"]) or True)                     # round 1 starts
_run5(1000 + 3600 * 6, _ref)                                                # round 2 (long after: no wait) is refused
st = json.loads((_d / "conflicts.json").read_text())["74"]
assert st["rounds"] == 1 and "at" not in st, st                            # not marked as running, no cooldown stamp
_p[0] = pr(74, "lane/74", auto=True, head="h1")
_run5(1000 + 3600 * 6 + 1, lambda a: tried.append(a["round"]) or True)     # same main: still held by the refusal record
print("ok #4218 refused round 2 leaves no running record")

# #5281: a conflict in list files only is merged by script (no model) before any resolve run; anything else still gets the resolver
_mu, _calls = R.mech_update, []
try:
    R.mech_update = lambda pr, br, log=None: _calls.append((pr, br)) or (0, "", "a" * 40)
    assert W.mech_first({"pr": 5, "branch": "lane/5", "repo": ""}) and _calls == [(5, "lane/5")]
    assert not W.mech_first({"pr": 6, "branch": "lane/6", "repo": "o/game"}) and len(_calls) == 1      # the list files are INFRA's
    R.mech_update = lambda pr, br, log=None: (2, "CONFLICTS", "")
    assert not W.mech_first({"pr": 5, "branch": "lane/5", "repo": ""})
    def _boom(*a, **k): raise OSError("no git")
    R.mech_update = _boom
    assert not W.mech_first({"pr": 5, "branch": "lane/5", "repo": ""})
finally: R.mech_update = _mu
assert "mech_first" in inspect.getsource(W.conflicts_tick)
print("ok #5281 the watchdog tries the mechanical merge first")
# #5196: a merged PR number mentioned in a PR body is not an issue: the watchdog's lookup reads it once, remembers it, and never asks the PR lookup about it
_old = (W.log, W.tell, W._pl_read, _remote.pr_where, W.R.RUNS, W.R.gh, _repos.GAME)
reads, looked = [], []
def _gh(*a, **k):
    if a[0] != "api": return 0, "[]"
    n = int(a[1].rsplit("/", 1)[1]); reads.append(n)
    return 0, json.dumps({"number": n, **({"pull_request": {}} if n == 3962 else {})})
_mention = [{**pr(75, "claude/x-y", auto=True, body="After #3962, part of the #70 work"), "files": []}]
W.log = W.tell = lambda *a, **k: None; W.R.RUNS = Path(tempfile.mkdtemp()); W.R.gh = _gh; _repos.GAME = ""
_remote.pr_where = lambda n, run=None, **k: looked.append(n) or (None, None, None)
W._pl_read = lambda f: (0, json.dumps(_mention))
try:
    for _ in range(3): W.conflicts_tick([])
finally:
    W.log, W.tell, W._pl_read, _remote.pr_where, W.R.RUNS, W.R.gh, _repos.GAME = _old
assert looked == [70, 70, 70] and reads.count(3962) == 1, (looked, reads)
print("ok #5196 a PR number mentioned in a body is read once and dropped")

# #5461: a failed read of the GAME list keeps every game:* record (rounds, cooldown, refusal, skip line); it is not "no open GAME PR"
def _game_run(prs_infra, prs_game, now, start=lambda a: True):
    """One tick on _d: prs_game None = the GAME list is unreadable. -> [(repo, pr, do)]"""
    acts = C.tick(set(), lambda ns: set(), lambda *a: (0, ""), start, said.append, _d / "conflicts.json", now=now, read_prs=lambda: prs_infra,
                  game=GAME_REPO, read_game=lambda: prs_game, note=notes.append, main=lambda: "m1")
    return [(a["repo"], a["pr"], a["do"]) for a in acts]
def _files(): return {f: json.loads((_d / f"{f}.json").read_text()) for f in ("conflicts", "conflict_refused", "conflict_skips")}
_d = Path(tempfile.mkdtemp()); said, notes = [], []
_g = [pr(5, "lane/60", auto=True), lab(pr(6, "lane/62", comments=["VERDICT: PASS"]), "owner-merge"), pr(7, "lane/63", auto=True), pr(8, "claude/x", auto=True), pr(9, "lane/64")]
_game_run([], [_g[1]], 1000)                                                          # game:6 held, round 1
_game_run([], _g[:2], 1000 + 60, start=lambda a: a["pr"] != 5)                        # nothing yet refused
(_d / "conflicts.json").write_text(json.dumps({**_files()["conflicts"], "game:7": {"n": 63, "rounds": 2, "head": "a1", "told": False, "at": -100000}}))
_game_run([], _g, 1000 + 120, start=lambda a: (a.update(why="LIMIT: x"), False)[1] if a["pr"] == 5 else True)
(_d / "conflict_refused.json").write_text(json.dumps({"game:5": {"head": "a1", "main": "m1", "reason": C.REFUSED + "LIMIT: x"}}))
(_d / "conflicts.json").write_text(json.dumps({k: v for k, v in _files()["conflicts"].items() if k != "game:5"}))
_game_run([], _g, 1000 + 180)
before = _files()
assert set(before["conflicts"]) == {"game:6", "game:7"} and before["conflicts"]["game:7"]["told"], before
assert set(before["conflict_refused"]) == {"game:5"} and set(before["conflict_skips"]) == {"game:5", "game:6", "game:7", "game:8", "game:9"}, before
said.clear(); notes.clear()
assert _game_run([], None, 1000 + 240) == []
assert _files() == before, _files()                                                   # all three files unchanged
assert _game_run([], _g, 1000 + 300) == [] and said == [] and notes == [], (said, notes)   # inside the cooldown: no run, nothing said again
print("ok #5461 failed GAME list keeps the game records")

# #5461: the same tick serves INFRA as usual: a dirty INFRA PR starts, one that left the list loses its record
(_d / "conflicts.json").write_text(json.dumps({**before["conflicts"], "77": {"n": 70, "rounds": 1, "head": "a1", "told": False, "at": 0}}))
assert _game_run([pr(5, "lane/50", auto=True)], None, 1000 + 360) == [("", 5, "start")]
assert set(_files()["conflicts"]) == {"game:6", "game:7", "5"}, _files()
assert set(_files()["conflict_skips"]) == set(before["conflict_skips"])
# a readable GAME list without the PR (also an empty one) still drops its records
_game_run([], [_g[3]], 1000 + 420)
assert set(_files()["conflicts"]) == set() and _files()["conflict_refused"] == {} and set(_files()["conflict_skips"]) == {"game:8"}, _files()
_game_run([], [_g[0]], 1000 + 480, start=lambda a: (a.update(why="LIMIT: x"), False)[1])
_game_run([], [], 1000 + 540)
assert _files() == {"conflicts": {}, "conflict_refused": {}, "conflict_skips": {}}, _files()
print("ok #5461 a readable GAME list still drops records; INFRA unaffected")
