# #4957: day rule (more than 5 REAL model starts of one task in an Israel day = parked) and the wait throttle (a run that only waited is not re-entered for 30 min).
# Replays 17-18 Dec (3893, 3978, 4345: a waiting PR re-entered every ~5 min, no model) and 20 Dec (4172, 4233: an unreadable gate = RETRY every ~5 min).
# Run: python3 tools/runner/test_4957_day_rule.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-4957-"); os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys, calendar; sys.argv.append("--dry-run")
import repos; repos.GAME = ""
import runner as r, starts, israel_time

RUNS = r.RUNS
alarms = []
DAY_PARK = starts.ON_DAY
starts.ON_DAY = lambda n, lim: alarms.append((n, lim))
T0 = calendar.timegm((2026, 12, 18, 0, 5, 0))             # 18 Dec 02:05 Israel (UTC+2)
real = lambda n, t, what="remote-%d": starts.take(n, what % n if "%d" in what else what, runs=RUNS, day_lim=5, now=t)   # lim stays the config cap (6)

# 1. six real worker / fix starts in an Israel day: the 6th is parked, ONE alarm
for i in range(5): real(3893, T0 + i * 3600)
assert starts.day_count(3893, RUNS, T0) == 5 and not alarms
try: real(3893, T0 + 6 * 3600, "send"); raise AssertionError("6th real start of the day")
except starts.LimitHit as e: assert "more than 5" in str(e)
try: real(3893, T0 + 7 * 3600); raise AssertionError("still refused")
except starts.LimitHit: pass
assert alarms == [(3893, 5)], alarms
# the next Israel day (23:59 -> 00:01 Israel) starts at 0
assert israel_time.day(calendar.timegm((2026, 12, 18, 21, 59, 0))) == "2026-12-18" and israel_time.day(calendar.timegm((2026, 12, 18, 22, 1, 0))) == "2026-12-19"
real(3893, calendar.timegm((2026, 12, 18, 22, 1, 0)))
# end_run / reset do not give the day count back; a hand reset (starts.py reset) does
starts.end_run(4001, RUNS)
for i in range(5): real(4002, T0 + i)
starts.end_run(4002, RUNS); starts.reset(4002, RUNS)
try: real(4002, T0 + 100); raise AssertionError("6th after end_run / reset")
except starts.LimitHit: pass
starts.clear_day(4002, RUNS); real(4002, T0 + 200)
# not counted: review / resolve / approver / tester starts, and a refunded start
for w in ("review-4003", "resolve-4003", "approver-9", "test-4003"):
    for i in range(8): real(4003, T0 + i, w)
assert starts.day_count(4003, RUNS, T0) == 0
for i in range(5): real(4004, T0 + i)
base = starts.count(4004, RUNS) - 1
starts.refund(4004, base, RUNS)                            # one start given back: the day has room for one more
real(4004, T0 + 9)
# old waiting path: take (free) + refund, 25 times: never counted, never parked
for _ in range(25):
    b = starts.count(3978, RUNS); starts.take(3978, "review-3978", runs=RUNS, day_lim=5); starts.refund(3978, b, RUNS, "merge-OK")
assert starts.day_count(3978, RUNS) == 0 and (3978, 5) not in alarms
# an explicit lim (tests, hand calls) leaves the day rule off
for i in range(9): starts.take(4005, "remote-4005", runs=RUNS, lim=20)
assert starts.day_count(4005, RUNS) == 9

# 2. the throttle: the waiting pattern (a run every ~5 min, no model call, same head and gate) is entered at most twice an hour and never parked
FP, entered = '["aaa", "PASS", [], "closed"]', 0
for n in (3893, 3978, 4345, 4172, 4233):
    entered = 0
    for i in range(36):                                    # 3 hours, one pass every 5 min
        t = T0 + i * 300
        if starts.throttled(n, FP, RUNS, t): continue
        entered += 1; starts.note_wait(n, FP, RUNS, t)    # the run ended WAITING / RETRY with no model call
    assert entered <= 6, (n, entered)                       # 30 min throttle = 1 entry per 35 min pass cycle (<= 2 an hour)
    assert starts.day_count(n, RUNS, T0) == 0 or n == 3893
assert (3978, 5) not in alarms and (4345, 5) not in alarms and (4172, 5) not in alarms and (4233, 5) not in alarms
# a changed head or gate, an empty fingerprint, or a run that did work ends the throttle at once
starts.note_wait(5001, FP, RUNS, T0)
assert starts.throttled(5001, FP, RUNS, T0 + 60) and not starts.throttled(5001, '["bbb", "PASS", [], "closed"]', RUNS, T0 + 60) and not starts.throttled(5001, '["aaa", "PASS", [], "open"]', RUNS, T0 + 60)
assert not starts.throttled(5001, "", RUNS, T0 + 60) and not starts.throttled(5001, FP, RUNS, T0 + 31 * 60)
starts.note_ran(5001, RUNS); assert not starts.throttled(5001, FP, RUNS, T0 + 60)

# 3. process_one end to end with a fake run: waiting, same fingerprint -> the 2nd pass does not enter; a model start in the run -> no throttle; changed fingerprint -> entered
calls, fp = [], [FP]
WAIT_FP = r.wait_fp
r.wait_fp = lambda n: fp[0]
def fake(issue, where):
    calls.append(issue["number"])
    if issue["number"] == 6002: starts.take(6002, "remote-6002", runs=RUNS, day_lim=5)      # a worker start in this run
    return "WAITING: x"
r.process_locked = fake
r.clear_pass = lambda n: None
issue = lambda n: {"number": n, "labels": ["pack"], "title": "t", "createdAt": "", "body": ""}
for _ in range(4): r.process_one(issue(6001), "remote")
assert calls == [6001], calls                              # entered once, throttled after
fp[0] = '["new head"]'; r.process_one(issue(6001), "remote"); assert calls == [6001, 6001]
for _ in range(3): r.process_one(issue(6002), "remote")
assert calls.count(6002) == 3                              # a run with a model start is never throttled

# 3b. a run that called a FREE model (review / resolve / approver / tester) and ended WAITING is not throttled
def fake2(issue, where):
    calls.append(issue["number"]); starts.take(issue["number"], "review-%d" % issue["number"], runs=RUNS, day_lim=5); return "WAITING: x"
r.process_locked = fake2
for _ in range(3): r.process_one(issue(6003), "remote")
assert calls.count(6003) == 3, calls
starts.take(6004, "approver-9", runs=RUNS, day_lim=5); s0 = starts.seq(6004, RUNS); starts.end_run(6004, RUNS); assert starts.seq(6004, RUNS) == s0 == 1   # a gate start counts; end_run keeps it

# 3c. wait_fp: pending CI going green, a new PR comment (owner answer, verdict) or a new issue comment end the throttle at once
import json as _j
r.wait_fp = WAIT_FP
pj = {"number": 7, "state": "OPEN", "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": "a" * 40, "headRefName": "lane/6005", "commits": [],
      "comments": [{"body": "x", "createdAt": "2026-12-20T10:00:00Z", "author": {"login": "someone"}}],
      "statusCheckRollup": [{"name": "tools", "status": "COMPLETED", "conclusion": "SUCCESS"}, {"name": "tests", "status": "IN_PROGRESS", "conclusion": ""}]}
icomments = [[]]
orig_gh = r.gh
r.gh = lambda *a, **k: (0, _j.dumps({"comments": icomments[0]}))
cur = [pj]
r.resume_lookup = lambda n: r.resume_info(n, cur[0])
r.MERGE_OK = lambda pr, sha, issues: "closed"
f0 = r.wait_fp(6005); assert f0
assert r.wait_fp(6005) == f0                                              # unchanged: same fingerprint
done = _j.loads(_j.dumps(pj)); done["statusCheckRollup"][1].update(status="COMPLETED", conclusion="SUCCESS")
cur[0] = done; f1 = r.wait_fp(6005); assert f1 != f0                       # CI pending -> green
cur[0] = pj
pj2 = _j.loads(_j.dumps(pj)); pj2["comments"].append({"body": "ok", "createdAt": "2026-12-20T11:00:00Z", "author": {"login": "owner"}})
cur[0] = pj2; assert r.wait_fp(6005) != f0                                 # a new PR comment
cur[0] = pj; icomments[0] = [{"body": "owner answer", "createdAt": "2026-12-20T12:00:00Z"}]; assert r.wait_fp(6005) != f0   # a new issue comment
icomments[0] = []; r.MERGE_OK = lambda pr, sha, issues: "open"; assert r.wait_fp(6005) != f0   # the gate opens
r.gh = orig_gh

# 3d. #5329: the hourly limit: 22 Dec 17:00-18:00, task 5254 was entered 4 times (17:10, 17:21, 17:36, 17:57) with no model call: a main merge moved the head, CI finished, a comment came
import time as _t
CLOCK, REAL_TIME = [0], _t.time
_t.time = lambda: CLOCK[0]
H17 = calendar.timegm((2026, 12, 22, 15, 0, 0))           # 17:00 Israel (UTC+2)
hits = []
def ran(result="WAITING: x", model=False):
    def f(issue, where):
        hits.append(int((CLOCK[0] - H17) // 60))
        if model: starts.take(issue["number"], "review-%d" % issue["number"], runs=RUNS, day_lim=5)
        return result
    r.process_locked = f
def world(head="a", red=(), pending=0, talk=0, verdict="VERDICT: PASS", gate="closed", approver=""):
    cur[0] = {"pr": 7, "sha": head * 40, "verdict": verdict, "ci_red": list(red), "ci_open": pending, "talk": [talk]}
    r.MERGE_OK = lambda pr, sha, issues: gate
    r._approved_for = lambda pr, sha, issues: approver == "approved"
    r.APPROVER_STUCK = lambda pr, sha, issues: "" if approver == "approved" else approver
r.resume_lookup = lambda n: cur[0]
SAVED = r._approved_for, r.APPROVER_STUCK
def enter(n, minute, **w):
    """One pass of the runner at 17:<minute>. -> True when the task was entered."""
    CLOCK[0] = H17 + minute * 60; world(**w); before_ = len(hits); r.process_one(issue(n), "remote"); return len(hits) > before_
ran()
assert [enter(5254, 10), enter(5254, 21, head="b", pending=3), enter(5254, 36, head="b", pending=0), enter(5254, 57, head="b", talk=1)] == [True, True, False, False], hits
assert not enter(5254, 69, head="c") and enter(5254, 71, head="c")          # 60 min after the first of the two: entered again
# every 5 min a new head, 3 hours: never more than 2 entries in any 60 min
hits.clear()
for m in range(0, 180, 5): enter(5255, m, head="abcdef"[m // 5 % 6], talk=m)
assert len(hits) >= 5 and all(sum(a <= h < a + 60 for h in hits) <= 2 for a in range(180)), hits
# a changed verdict, a new red check, a changed owner gate or approver gate, or an owner answer waiting for the task enters at once
for k, w in enumerate(({"verdict": "VERDICT: FAIL"}, {"red": ["tools"]}, {"gate": "open"}, {"approver": "approved"}, {"approver": "rejected"})):
    n = 5260 + k
    assert enter(n, 0) and enter(n, 5, head="b") and not enter(n, 10, head="c"), w
    assert enter(n, 11, head="c", **w), w
    assert not enter(n, 16, head="d", **w), (w, "the same new state is no second reason")
assert enter(5266, 0) and enter(5266, 5, head="b") and not enter(5266, 10, head="c")
r.answer_file(5266).write_text('{"answer": "a"}'); assert enter(5266, 11, head="c")
# RETRY counts like WAITING; a run with a model call does not count, and the pass after it is not held back
ran("RETRY: x"); assert enter(5270, 0) and enter(5270, 5, head="b") and not enter(5270, 10, head="c")
ran(model=True); assert all(enter(5271, m, head=h) for m, h in ((0, "a"), (5, "b"), (10, "c"), (15, "d")))
ran(); assert enter(5272, 0) and enter(5272, 5, head="b")
ran(model=True); assert enter(5272, 10, verdict="VERDICT: FAIL"); assert enter(5272, 15, verdict="VERDICT: FAIL", head="c")
# a hand reset frees it; no park, no label, no model call from the limit
ran(); assert enter(5273, 0) and enter(5273, 5, head="b") and not enter(5273, 10, head="c")
starts.clear_day(5273, RUNS); assert enter(5273, 11, head="c")
assert not [a for a in alarms if a[0] >= 5254] and all(not starts.hit(n, RUNS) and starts.seq(n, RUNS) == 0 for n in (5254, 5255, 5273))
r._approved_for, r.APPROVER_STUCK = SAVED; _t.time = REAL_TIME

# 4. the runner's park: blocked + manual, one comment, one DAYCAP line, no planner / diagnosis issue
labels, said, told = [], [], []
r.set_labels = lambda n, add=(), remove=(): labels.append((n, tuple(add), tuple(remove)))
r.gh = lambda *a, **k: said.append(a) or (0, "")
r.tell_orchestrator = lambda t: told.append(t)
r.day_park(4172, 5)
assert labels == [(4172, ("blocked", "hand"), ("in-progress", "ready-for-agent"))] and len(said) == 1 and len(told) == 1 and told[0].startswith("DAYCAP #4172")
assert DAY_PARK is r.day_park

# 5. #5094: a review started by hand is logged review-<n>-pr<pr> and never counted; a by-hand fix is
def hand_start(n, task, cwd, model=None, effort=None, take_as=None):                 # fake remote.start: takes like remote.launch
    try: starts.take(n, take_as or f"remote-{n}", runs=RUNS)
    except starts.LimitHit as e: return {"ok": False, "error": str(e)}
    return {"ok": True, "url": "u"}
hand = lambda n, kind, text="": r.cloud_job(n, kind, text, pr_for=lambda k: (7, "lane/%d" % k), pr_view=lambda p: {}, start=hand_start)
r.remote_review_prompt = r.remote_fix_prompt = lambda *a, **k: "task"
for _ in range(6):
    out = hand(7001, "review"); assert out == "started u", out
assert [e["what"] for e in starts._read(7001, RUNS)["log"]] == ["review-7001-pr7"] * 6
assert starts.count(7001, RUNS) == 0 and starts.day_count(7001, RUNS) == 0 and not starts.hit(7001, RUNS) and (7001, 5) not in alarms
r.has_points = lambda t: True
r.fix_lock = lambda *a, **k: (lambda: (True, ""), lambda: None, lambda: None)
assert hand(7002, "fix", "1. point") == "started u"
assert starts.count(7002, RUNS) == 1 and starts.day_count(7002, RUNS) == 1
print("ok")
