# Tests for fixlock (#1473: one fix session per PR head): python3 tools/runner/test_fixlock.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # #229: tests never write to the live .runs
os.environ["OREN_TEST"] = "1"
import fixlock as FL
import runner as r

H1, H2 = "a" * 40, "b" * 40
T = 1_800_000_000.0

# the lock: one holder per (issue, head); a second start is refused and logged with who holds it
assert FL.take(7, H1, "run-7", now=T) == (True, "")
ok, why = FL.take(7, H1, "cloud-fix", now=T + 60)
assert not ok and "run-7" in why and "#7" in why, why
assert "cloud-fix" in FL.log_text() and "refused" in FL.log_text(), FL.log_text()               # logged
assert FL.take(7, H2, "run-7", now=T + 60)[0]                                                    # a new head (the fix was pushed) = a new round
assert FL.take(8, H1, "run-8", now=T + 60)[0]                                                    # another issue
# a dead or finished round frees the lock: release, or the time limit
FL.release(7, H1, "run-7"); assert FL.take(7, H1, "again", now=T + 120)[0]
FL.release(7, H1, "someone else"); assert not FL.take(7, H1, "third", now=T + 130)[0]            # only the holder releases
assert not FL.take(7, H1, "third", now=T + 120 + FL.LIMIT_S - 1)[0]
assert FL.take(7, H1, "after the limit", now=T + 120 + FL.LIMIT_S + 1)[0]                              # a dead round never keeps a PR locked
assert FL.take(9, "", "run-9", now=T)[0] and not FL.take(9, "", "x", now=T)[0]                   # unknown head: still one per issue

# the paths: remote_fix (run / auto-resume), cloud_job fix (by hand): two starts for one head = one cloud session
sessions, sent = [], []
def start(n, text, cwd, **k): sessions.append(n); return {"ok": True, "url": "u"}
done = lambda: {"state": "done", "line": "RESULT: DONE https://p"}
def lock(who, head="c" * 40, n=7): return (lambda: FL.take(n, head, who, now=T + 5000), lambda: FL.release(n, head, who))
assert r.remote_fix(7, "", "FIX x", None, start, done, lambda s: None, lambda: 0, lock=lock("run-7")) == "RESULT: DONE https://p"
assert sessions == [7]
# the first round is still running (lock held): the second path starts no session and sends nothing, it waits for the same result
assert FL.take(7, "d" * 40, "run-7", now=T + 5000)[0]
res = r.remote_fix(7, "s1", "FIX x", lambda s, x: sent.append(s) or {"ok": True}, start, done, lambda s: None, lambda: 0, lock=lock("auto-resume", "d" * 40))
assert sessions == [7] and sent == [] and res == "RESULT: DONE https://p", (sessions, sent, res)
# A live holder can take longer than the red-P0 silence threshold. If it releases
# without posting a result, the waiter should name the lock and start nothing.
elapsed = 0
live_lock = r.fix_lock(7, None, "lock waiter")
# No PR uses the empty-head key.
assert FL.take(7, "", "active holder")[0]
def tick_holder(seconds):
    global elapsed
    elapsed += seconds
    assert elapsed <= 1200
    if elapsed == 1200:
        FL.release(7, "", "active holder")
res = r.remote_fix(7, "", "FIX x", None, start, lambda: {"state": "working"},
                   tick_holder, lambda: elapsed, lock=live_lock, life=lambda: "same",
                   dead_s=3600, labels=["P0", "main-red"])
assert elapsed == 1200 and sessions == [7] and "lock" in res and "silent" not in res, res
# #6057: a RESULT posted between the status read and the lock check is still read (never STUCK)
reads = iter([{"state": "working"}, done()])
assert r.wait_remote(lambda: next(reads), lambda s: None, lambda: 0, None, waiting_on=lambda: False)["line"] == "RESULT: DONE https://p"
# #6057: a replaced silent session renews the lock and the PR claim: the holder is alive past the first LIMIT_S
assert FL.take(71, "7" * 40, "run-71", now=T, pr=700)[0]
FL.mark_started(71, "7" * 40, "run-71", pr=700, now=T + 6000)
late = T + FL.LIMIT_S + 60
assert FL.running(71, "7" * 40, 700, now=late) and FL.running(72, "8" * 40, 700, now=late)
assert not FL.take(71, "7" * 40, "x", now=late)[0] and not FL.take(72, "8" * 40, "y", now=late, pr=700)[0]
assert not FL.running(71, "7" * 40, 700, now=T + 6000 + FL.LIMIT_S + 1)      # still ends: a dead round never keeps a PR locked

# a finished round (remote_fix returns) frees its lock, even when the wait ends in an error
def boom(): raise r.Ended("x")
try: r.remote_fix(7, "", "FIX x", None, start, boom, lambda s: None, lambda: 0, lock=lock("run-7", "e" * 40))
except r.Ended: pass
assert FL.take(7, "e" * 40, "next", now=T + 5000)[0]
# by hand: cloud_job refuses a second fix for the same head and starts none
FL.release(7, "d" * 40, "run-7")
r.head_oid = lambda pr: "f" * 40
cj = lambda: r.cloud_job(7, "fix", "FIX y", pr_for=lambda k: (50, "lane/7"), start=lambda n, t, c, **k: start(n, t, c))
n0 = len(sessions); a = cj(); b = cj()
assert a.startswith("started") and "already running" in b and len(sessions) == n0 + 1, (a, b)
assert r.cloud_job(7, "review", pr_for=lambda k: (50, "lane/7"), start=lambda n, t, c, **k: start(n, t, c)).startswith("started")   # reviews take no fix lock
print("ok #1473 one fix session per PR head")

# #3137: a refused start leaves no phantom lock; a never-started lock is swept; a started one stays
r.head_oid = lambda pr: "9" * 40
lockf = FL._path(7, "9" * 40)
lockf.unlink(missing_ok=True)
res = r.cloud_job(7, "fix", "FIX z", pr_for=lambda k: (50, "lane/7"), start=lambda n, t, c, **k: {"ok": False, "error": "BLOCKED: 10 model starts, limit 10"})
assert res.startswith("cloud start failed") and not lockf.exists(), (res, lockf.exists())      # refused start: no lock file
def boom(n, t, c, **k): raise RuntimeError("x")
try: r.cloud_job(7, "fix", "FIX z", pr_for=lambda k: (50, "lane/7"), start=boom)
except RuntimeError: pass
assert not lockf.exists()                                                                       # a start that raised: no lock either
assert r.cloud_job(7, "fix", "FIX z", pr_for=lambda k: (50, "lane/7"), start=lambda n, t, c, **k: {"ok": True, "url": "u"}).startswith("started")
import json as _j
assert _j.loads(lockf.read_text())["started"] is True                                           # started session: lock is a real round
FL.release(7, "9" * 40, "cloud-fix by hand")
FL.take(7, "9" * 40, "x", now=T); assert lockf.name not in FL.sweep(T + 60) and lockf.exists()               # young unstarted lock: grace
assert lockf.name in FL.sweep(T + FL.UNSTARTED_S + 1) and not lockf.exists()                  # never started: watchdog sweep drops it
FL.take(7, "9" * 40, "x", now=T); FL.mark_started(7, "9" * 40, "x"); assert lockf.name not in FL.sweep(T + 99999)   # started: kept
FL.release(7, "9" * 40, "x")
print("ok #3137 phantom fix lock")

# #5913: one PR fixing several issues (#5076, #5118, #5135 share PR 5850): at most one fix run per PR head; the others wait, no model start, no STUCK
PR, A, B, C = 5850, 5076, 5118, 5135
head = ["1" * 40]
r.head_oid = r.head_oid_live = lambda pr: head[0]
r.pr_is_open = lambda pr: True
r.kick_pass = lambda: None
starts_ = []
def cloud(n, t, c, **k): starts_.append(n); return {"ok": True, "url": "u"}
take_a, release_a, mark_a, _ = r.fix_lock(A, PR, "run-a")
assert take_a()[0]; mark_a()
for other in (B, C):                                                  # while A's round runs: nobody else starts one, by hand either
    ok, why = r.fix_lock(other, PR, "run-b")[0]()
    assert not ok and f"#{A}" in why, why
    out = r.cloud_job(other, "fix", "FIX y", pr_for=lambda k: (PR, "owner/x"), start=cloud)
    assert out.startswith("refused") and not starts_, (out, starts_)
release_a()                                                           # A's round ended and the head did not move: still one run per head
assert not r.fix_lock(B, PR, "run-b")[0]()[0]
again = r.fix_lock(A, PR, "run-a again")
assert again[0]()[0]                                                  # the holder itself may go again (its own retry, #1473 as before)
again[1]()                                                            # even refused at the start, the head's first run still counts
assert not r.fix_lock(B, PR, "run-b")[0]()[0]
# the waiter: holds no lane, starts nothing, goes back to the review only when the holder's round is over and the head moved
polls = []
def tick(s):
    polls.append(r._pass_file(B).exists())
    if len(polls) == 3: head[0] = "2" * 40                            # the holder pushed
    assert len(polls) < 9, "the waiter never woke"
r._pass_file(B).unlink(missing_ok=True)
assert r.shared_fix_wait(B, PR, sleep=tick) is True and len(polls) == 3 and all(polls), polls
assert not r._pass_file(B).exists() and not starts_                   # holds its lane again, started no model
# a waiter is not woken by a head that moved while the holder's round still runs (the holder has not finished)
take_a2, release_a2, mark_a2, _ = r.fix_lock(A, PR, "run-a2"); assert take_a2()[0]; mark_a2()
head[0] = "3" * 40; polls.clear()
def tick2(s):
    polls.append(1)
    if len(polls) == 4: release_a2()
    assert len(polls) < 9
assert r.shared_fix_wait(C, PR, sleep=tick2) is True and len(polls) == 4, polls
# the run ends while waiting (issue closed by the merge): Ended, never Blocked
head[0] = "1" * 40
try: r.shared_fix_wait(B, PR, sleep=lambda s: None, ended=lambda: True); raise AssertionError("no Ended")
except r.Ended: pass
# nobody holds the head: no wait, this issue now holds it
head[0] = "4" * 40
assert r.shared_fix_wait(B, PR, sleep=lambda s: (_ for _ in ()).throw(AssertionError("slept"))) is False
assert not r.fix_lock(C, PR, "run-c")[0]()[0]
FL.end(PR, B)
# a refused start ran no model: the head is free for the others
head[0] = "5" * 40
out = r.cloud_job(A, "fix", "FIX y", pr_for=lambda k: (PR, "owner/x"), start=lambda n, t, c, **k: {"ok": False, "error": "refused"})
assert out.startswith("cloud start failed"), out
assert r.cloud_job(B, "fix", "FIX y", pr_for=lambda k: (PR, "owner/x"), start=cloud).startswith("started") and starts_ == [B]
# the watchdog sees the holder's RESULT (#4704): its round is over, the pushed head is free
import datetime, lane_count as L
head[0] = "6" * 40
assert not r.fix_lock(C, PR, "run-c")[0]()[0]                         # B's hand round still counts as running
later = datetime.datetime.fromtimestamp(__import__("time").time() + 60, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
assert B in L.sweep_fix_locks(r.RUNS, 0, lambda n: [{"body": "RESULT: DONE x", "createdAt": later, "author": {"login": r.trust.OWNER}}] if n == B else [])
assert r.fix_lock(C, PR, "run-c")[0]()[0]
# the run's review-fix and CI-red rounds both wait first
import inspect
src = inspect.getsource(r)
assert "shared_fix_wait(n, _np, log, over)" in src and "shared_fix_wait(n, pr, log, over) or (ci_fix_round(" in src
print("ok #5913 one fix run per head of a shared PR")
