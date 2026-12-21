# #1259: a lane can never loop (resume, fix, review, test again) without a limit.
# python3 tools/runner/test_loop_limit.py
import json, os, tempfile, importlib
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"; os.environ["HYGIENE_DIAGNOSIS"] = "off"   # #4343: pins today's diagnosis issue
import re, sys, trust
_login = trust.login
trust.login = lambda c: _login(c) or ("igalgerman" if isinstance(c, dict) else "")
sys.argv.append("--dry-run")
import repos; repos.GAME = ""
import runner as r; r.FACTORY_MAX = 100   # #3766
import remote, starts
from pathlib import Path

RUNS = Path(os.environ["RUNNER_RUNS"])
LIM = 10

# ---- the counter: persisted, survives a runner restart (module reload), at the limit nothing starts + ONE alarm ----
fired = []
starts.ON_LIMIT = lambda n, c, what: fired.append((n, c, what))
for k in range(LIM): starts.take(901, "worker", lim=LIM)
assert starts.count(901) == LIM
importlib.reload(starts)                                   # a runner restart: only the file is left
starts.day_limit = lambda: 0      # #4957: this suite starts one issue many times; the day rule has its own test (test_4957_day_rule.py)
assert starts.count(901) == LIM, "the count must survive a restart"
starts.ON_LIMIT = lambda n, c, what: fired.append((n, c, what))
for _ in range(3):
    try: starts.take(901, "fix", lim=LIM); raise SystemExit("start past the limit")
    except starts.LimitHit: pass
assert fired == [(901, LIM, "fix")], fired                 # one alarm, not one per try
assert starts.hit(901)
starts.take(0, "desk", lim=LIM); starts.take(None, "retro", lim=LIM)   # not an issue: never counted
starts.take(902, "review", lim=0); assert starts.count(902) == 0       # 0 = off (the switch back)
starts.reset(901); assert starts.count(901) == 0 and not starts.hit(901)
print("ok counter")

# ---- every start path counts: remote.launch, remote.send, agent() ----
real_limit = starts.limit
starts.limit = lambda: LIM
ran = []
def fake_run(cmd, env=None):
    ran.append(cmd)
    if cmd[:1] == [remote.CLAUDE]: return 0, json.dumps({"ok": True})
    return 0, ""
assert remote.launch(903, "task", ".", run=fake_run)["ok"]
assert remote.send("sess", "fix this", run=fake_run, n=903)["ok"]
r.claude_hidden = lambda *a, **k: "RESULT: DONE x"
r.agent("issue-903", "p", ".", [], RUNS / "x.log", "RESULT:", 903, "worker")
assert starts.count(903) == 3, starts.count(903)
assert remote.launch(0, "observer", ".", run=fake_run, name="cloud-observer", desk=True)["ok"] and starts.count(0) == 0   # desks are no issue
print("ok paths count")

# ---- the limit park: blocked + manual, in-progress and ready-for-agent off, ONE alarm ----
labels, told, comments = [], [], []
r.set_labels = lambda n, add=(), remove=(): labels.append((n, tuple(add), tuple(remove)))
r.tell_orchestrator = lambda t: told.append(t)   # #2885: the start-limit line goes to the orchestrator only
r.gh = lambda *a, **k: (comments.append(a) if a[:2] == ("issue", "comment") else None) or (0, "")
starts.ON_LIMIT = r.limit_park
for k in range(LIM - 3): starts.take(903, "worker")
n_ran = len(ran)
s = remote.launch(903, "task", ".", run=fake_run)
assert not s["ok"] and s.get("limit") and len(ran) == n_ran, "at the limit no window may start"
try: remote.send("sess", "fix", run=fake_run, n=903); raise SystemExit("send past the limit")
except starts.LimitHit: pass
try: r.agent("issue-903-fix", "p", ".", [], RUNS / "x.log", "RESULT:", 903, "worker"); raise SystemExit("agent past the limit")
except starts.LimitHit: pass
assert len(ran) == n_ran
assert labels == [(903, ("blocked", "manual"), ("in-progress", "ready-for-agent"))], labels
assert len(told) == 1 and "#903" in told[0] and "starts.py reset 903" in told[0], told
assert len(comments) == 1
print("ok limit park")

# ---- no auto-resume of any kind after the park; a hand park (manual) is never unparked ----
def I(n, L): return {"number": n, "labels": list(L), "createdAt": "1", "body": "## Acceptance\n- x"}
info = lambda n: {"pr": 1157, "mergeable": "MERGEABLE", "verdict": "VERDICT: FIX x", "sha": "h"}
log = []
parked = [I(903, ["blocked", "manual", "ready-for-agent"]), I(904, ["blocked", "manual"])]
assert r.auto_resume(parked, info, lambda *a, **k: log.append(a), lambda *a: log.append(a), lambda t: log.append(t)) == [] and log == []
assert [i["number"] for i in r.ready_issues(parked + [I(905, ["ready-for-agent", "manual"])], set())] == []
r.gh = lambda *a, **k: (0, json.dumps([{"number": 904, "labels": [{"name": "blocked"}, {"name": "ready-for-human"}, {"name": "manual"}],
                                        "comments": [{"body": "QUESTION: a or b?", "createdAt": "1"}, {"body": "a", "createdAt": "2"}]}]))
r.where_of = lambda n: "remote"
resumed = []; r.resume_remote = lambda n, a: resumed.append(n)
remote.answer_after_question = lambda cs: "a"
assert r.resume_answered() == [] and resumed == [], "an answered question must not unpark a hand-parked issue"
print("ok hand park stays")

# ---- merge-OK wait: held for that head, not retried as a temporary error; no review/test while held ----
e = r.MergeOkWaiting("PR #1157 waits for the owner's merge-OK (head aaaaaaa)", pr=1157, sha="a" * 40, issues=[906])
r.MERGE_OK_POST = lambda *a, **k: None
assert r.merge_ok_hold(906, e)
gate = {"st": "closed"}
look = lambda n: {"pr": 1157, "mergeable": "MERGEABLE", "verdict": "VERDICT: PASS", "sha": "a" * 40, "test": "TEST: PASS"}
g = lambda pr, head, issues: gate["st"]
assert r.open_pr_resumes([I(906, ["ready-for-agent"])], look, gate=g) == [], "held head: nothing starts"
gate["st"] = "error"                                       # an unreadable gate stays a retry
assert [c["number"] for c in r.open_pr_resumes([I(906, ["ready-for-agent"])], look, gate=g)] == [906]
gate["st"] = "closed"; r.merge_ok_hold(906, e)
moved = lambda n: {**look(n), "sha": "b" * 40, "verdict": ""}
assert [c["number"] for c in r.open_pr_resumes([I(906, ["ready-for-agent"])], moved, gate=g)] == [906]   # head moved: a new run
r.merge_ok_hold(906, e); r.take_resume(906); r.take_resume_verdict(906); gate["st"] = "open"
assert [c["number"] for c in r.open_pr_resumes([I(906, ["ready-for-agent"])], look, gate=g)] == [906]    # the owner tapped: merge
# ---- #1355: a held head takes no slot in pass_choice: the next ready issue starts in its place ----
r.merge_ok_hold(906, e); gate["st"] = "closed"
held = r.held_refuse(g, look)
assert held(906) and not held(907), "held head is refused, another issue is not"
gate["st"] = "open"
assert not held(906), "open gate: picked up as today"
r.merge_ok_hold(906, e); gate["st"] = "closed"
assert not r.held_refuse(g, moved)(906), "head moved: picked up as today"
r.merge_ok_hold(906, e); gate["st"] = "closed"
_pool = [{"number": n, "labels": ["ready-for-agent", "pack"], "createdAt": str(n), "body": "## Acceptance\n- x", "title": "t"} for n in (906, 907)]
_pc = lambda refuse: [c["number"] for c, _ in r.pass_choice(_pool, 0, 1, {"lanes": 1, "stop": False, "week_pct": None, "limit_hit": False}, 0, lambda n: False, where=lambda n: "remote", refuse=refuse)]
assert _pc(r.held_refuse(g, look)) == [907], "the free slot goes to the next ready issue"
print("ok held head takes no slot")
unread = r.MergeOkWaiting("cannot read the owner gate of PR #1157 (merge-OK)", pr=1157, sha="a" * 40, issues=[906], unreadable=True)
assert not r.merge_ok_hold(907, unread) and r.is_transient(unread)   # unreadable: the old retry
print("ok merge-OK hold")

# ---- a live fix run is not ended by the watchdog safety net (#364) ----
NOW = 1_800_000_000
import time
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
pj = {"number": 1157, "state": "OPEN", "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": "abc", "createdAt": iso(NOW - 3600),
      "commits": [{"committedDate": iso(NOW - 1500)}], "comments": [{"body": "VERDICT: FIX old", "createdAt": iso(NOW - 7200)}]}
assert not r.net_due(pj, "review_fix", NOW), "the fix pushed and may still be working: never ended"
print("ok live fix kept")

# ---- replay of the #791 sequence (29 Nov): every restart path, one runner restart; it stops at the limit ----
starts.reset(791)
labels.clear(); told.clear(); comments.clear()
r.gh = lambda *a, **k: (comments.append(a) if a[:2] == ("issue", "comment") else None) or (0, "")
started = []
def L(what): # one cloud launch of the sequence
    res = remote.launch(791, what, ".", run=lambda c, env=None: (started.append(what) if c[1:2] == ["run"] else None) or (0, ""))
    return res["ok"]
def S(what):
    try: remote.send("sess", what, run=lambda c, env=None: (started.append(what), (0, json.dumps({"ok": True})))[1], n=791); return True
    except starts.LimitHit: return False
seq = [L, L, S,                 # 05:51 unpark -> review, fix
       L, S, L, L,              # 06:19 watchdog ends the run, new run: review, fix, review, test
       L, S, L, S, L, L, L,     # 07:45 head moved -> new run: 3 reviews, 2 fixes, 2 tests
       S, L, L]                 # 08:11 auto-resume at the top rung: fix, review, test
ok = []
for i, step in enumerate(seq):
    if i == 7: importlib.reload(starts); starts.limit = lambda: LIM; starts.ON_LIMIT = r.limit_park; remote.starts = starts; starts.day_limit = lambda: 0   # runner restart
    ok.append(step(f"step{i}"))
assert len(started) == LIM and ok == [True] * LIM + [False] * (len(seq) - LIM), (len(started), ok)
assert len(told) == 1 and labels == [(791, ("blocked", "manual"), ("in-progress", "ready-for-agent"))], (told, labels)
print("ok replay #791 stops at", LIM)
starts.limit = real_limit
print("ALL OK")

# ---- #1425: a rolling issue (the canary) counts its own run only; a limit on one issue never pauses the cloud ----
starts.ON_LIMIT = lambda *a: None
starts.reset(653)
for _ in range(LIM - 1): starts.take(653, "worker", lim=LIM)      # run 1 (finished) used most of the limit
starts.end_run(653)
assert starts.count(653) == 0, "a finished run resets the count"
for _ in range(LIM): starts.take(653, "worker", lim=LIM)           # run 2 starts again
try: starts.take(653, "worker", lim=LIM); raise SystemExit("a loop inside one run must still stop")
except starts.LimitHit: pass
starts.end_run(653); assert starts.hit(653) and starts.count(653) == LIM, "a parked issue is not reset by end_run"
starts.reset(653)
print("ok per-run count")
fake = lambda *a, **k: {"ok": False, "session": "", "url": "", "error": "LIMIT: #653: 10 model starts", "limit": True}
try: r.remote_worker(653, "pack", False, fake, None, None, None); raise SystemExit("limit must raise LimitHit")
except starts.LimitHit: pass
except r.Refused: raise SystemExit("a start limit must not be a cloud refusal")
assert not r.refusal_pauses("LIMIT: #653: 10 model starts (limit 10); x not started"), "a start limit never pauses cloud starts"
print("ok limit is no cloud refusal")

# ---- #1624: a reviewed PR that waits for its tester takes no plan lane ----
_pool2 = [{"number": n, "labels": ["ready-for-agent", "pack"], "createdAt": str(n), "body": "## Acceptance\n- x", "title": "t"} for n in (1562, 1700)]
_busy = {"number": 1600, "labels": ["in-progress", "pack"], "createdAt": "0", "body": "", "title": "t"}
_gv = {"lanes": 1, "stop": False, "week_pct": None, "limit_hit": False}
_pc2 = lambda tester, gv=_gv: [c["number"] for c, _ in r.pass_choice([_busy] + _pool2, 0, 1, gv, 0, lambda n: False, where=lambda n: "remote", tester=tester)]
assert _pc2(None) == [], "1 lane busy and no tester wait: nothing starts"
assert _pc2(lambda n: n == 1562) == [], "#3422: 1 lane busy + a waiting tester: a full cap holds the tester too (it starts when a lane frees)"
assert _pc2(lambda n: n == 1562, {**_gv, "stop": True}) == [], "the governor stop still holds the tester (counted in the governor)"
print("ok tester holds no plan lane")
