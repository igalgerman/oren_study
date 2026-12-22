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
