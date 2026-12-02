"""#866 cloud idle alarm: the decision with fake data, sender mocked. Run: python3 tools/runner/test_cloud_idle.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import time, cloud_idle as C
T0 = 1_800_000_000; M = 60
ts = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def cache(prog): return {"closed": [{"closedAt": ts(prog)}], "prs": [], "open": []}
sent = []
def go(st, now_min, prog_min, ready=3, beat=None):
    msg, st = C.tick(T0 + now_min * M, cache(T0 + prog_min * M), ready, beat, st, sent.append); return msg, st
# first look at 0 (restart never alarms at once); 29 min idle -> no; 31 -> one send
m, st = go({}, 0, 0); assert m is None
m, st = go(st, 29, 0); assert m is None and not sent
m, st = go(st, 31, 0); assert m and sent == [m], m
assert "31" in m and "3 משימות מוכנות" in m and "#" not in m          # no titles, no numbers of issues
# again within 3 h -> no; at 3 h -> one reminder
m, _ = go(st, 31 + 170, 0); assert m is None and len(sent) == 1
m, st = go(st, 31 + 181, 0); assert m and m.startswith("תזכורת") and len(sent) == 2
# progress back -> one 'back to work', then quiet
m, st = go(st, 400, 399); assert m == "חזר לעבוד" and len(sent) == 3
m, st = go(st, 401, 399); assert m is None
# a commit 10 min ago (31 min after the start) -> no alarm
s2 = []; m, st2 = C.tick(T0 + 31 * M, cache(T0 + 21 * M), 3, None, {"since": T0}, s2.append); assert m is None and not s2
# PC beat fresh (< 10 min) -> silent even when idle; stale beat -> speaks
m, _ = C.tick(T0 + 31 * M, cache(T0), 3, 120, {"since": T0}, s2.append); assert m is None
m, _ = C.tick(T0 + 31 * M, cache(T0), 3, 1200, {"since": T0}, s2.append); assert m and len(s2) == 1
# nothing ready -> no alarm
m, _ = C.tick(T0 + 99 * M, cache(T0), 0, None, {"since": T0}, s2.append); assert m is None
print("ok")
