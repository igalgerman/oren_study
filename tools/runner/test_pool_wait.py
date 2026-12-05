"""#2468: runner pool watch: job wait p90 > 5 min for 30 min -> ONE alarm (Slack dot + orchestrator, no owner mention). Fake backlog test. Run: python3 tools/runner/test_pool_wait.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import calendar, time
from pathlib import Path
import pool_wait as P

T0 = calendar.timegm((2026, 12, 5, 10, 0, 0))
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def job(created, wait=None):   # wait None = still queued
    return {"created_at": iso(created), "started_at": None if wait is None else iso(created + wait)}

# p90 and waits
assert P.p90([]) is None and P.p90([10]) == 10
assert P.p90(list(range(1, 11))) == 9 and P.p90([1] * 9 + [100]) == 1 and P.p90([1] * 8 + [100, 100]) == 100
assert P.waits([job(T0, 30), job(T0, None)], T0 + 600) == [30, 600]              # a queued job waits until now
assert P.waits([job(T0 - 3600, 30)], T0) == []                                     # an old job is not a sample

# healthy pool: waits of 20 s -> ok, no streak
healthy = lambda now: [job(now - 300, 20) for _ in range(10)]
k, st = P.decide({}, T0, healthy(T0)); assert k == "ok" and "since" not in st

# fake backlog: 20 jobs queued, 8 min old, none started -> breach starts; alarm only after 30 min of it
backlog = lambda now: [job(now - 480, None) for _ in range(20)]
k, st = P.decide({}, T0, backlog(T0)); assert k == "breach" and st["since"] == T0
k, st = P.decide(st, T0 + 25 * 60, backlog(T0 + 25 * 60)); assert k == "breach"
k, st = P.decide(st, T0 + 30 * 60, backlog(T0 + 30 * 60)); assert k == "alarm" and st["alarmed"]
k, st = P.decide(st, T0 + 40 * 60, backlog(T0 + 40 * 60)); assert k == "again"
k, st = P.decide(st, T0 + 50 * 60, healthy(T0 + 50 * 60)); assert k == "ok" and not st            # recovered: streak cleared
k, st = P.decide(st, T0 + 51 * 60, backlog(T0 + 51 * 60)); assert k == "breach" and st["since"] == T0 + 51 * 60   # a new streak restarts the clock
assert P.decide({"since": 5}, T0, None)[0] == "unreadable" and P.decide({"since": 5}, T0, [])[0] == "nodata"
# one slow job in ten does not breach (p90 nearest rank)
assert P.decide({}, T0, [job(T0 - 600, 20)] * 9 + [job(T0 - 600, 900)])[0] == "ok"

# tick: one alarm to Slack dot AND the orchestrator, then silent; no owner mention; failing sender never raises
sf = Path(tempfile.mkdtemp()) / "p.json"; sent = {"post": [], "tell": []}
tick = lambda now, jobs: P.tick(now, lambda: jobs, sent["post"].append, sent["tell"].append, sf, 5, 30, lambda *_: None)
assert tick(T0, backlog(T0)) == "breach" and not sent["post"]
assert tick(T0 + 31 * 60, backlog(T0 + 31 * 60)) == "alarm" and len(sent["post"]) == 1 and len(sent["tell"]) == 1
assert "@" not in sent["post"][0] and "owner" not in sent["post"][0].lower() and "30+ min" in sent["post"][0]
assert tick(T0 + 36 * 60, backlog(T0 + 36 * 60)) == "again" and len(sent["post"]) == 1
def bad(t): raise RuntimeError("slack down")
got = []; sf2 = Path(tempfile.mkdtemp()) / "p.json"
P.tick(T0, lambda: backlog(T0), bad, got.append, sf2, 5, 0, lambda *_: None); assert len(got) == 1
def boom(): raise OSError("gh down")
assert P.tick(T0, boom, got.append, got.append, sf2, 5, 30, lambda *_: None) == "unreadable"

# run(): gated by MIN_GAP_S; a test run without an injected read makes no gh call
class R: CFG = {"pool_wait_p90_min": 5, "pool_wait_for_min": 30}
sf3 = Path(tempfile.mkdtemp()) / "p.json"
assert P.run(R, print, got.append, now=T0, state_file=sf3, read=lambda: backlog(T0), post=got.append) == "breach"
assert P.run(R, print, got.append, now=T0 + 100, state_file=sf3, read=lambda: backlog(T0), post=got.append) is None
assert P.run(R, print, got.append) is None
print("test_pool_wait: ok")
