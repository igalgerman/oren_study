"""#866 cloud idle alarm: the decision with fake data, sender mocked. Run: python3 tools/runner/test_cloud_idle.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import time, cloud_idle as C
T0 = 1_800_000_000; M = 60
ts = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def cache(prog): return {"closed": [{"closedAt": ts(prog)}], "prs": [], "open": []}
sent = []
def go(st, now_min, prog_min, ready=3, beat=1200):   # beat 1200 s = the PC beat is stale (PC off)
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
s2 = []; m, st2 = C.tick(T0 + 31 * M, cache(T0 + 21 * M), 3, 1200, {"since": T0}, s2.append); assert m is None and not s2
# PC beat fresh (< 10 min) -> silent even when idle; stale beat -> speaks
m, _ = C.tick(T0 + 31 * M, cache(T0), 3, 120, {"since": T0}, s2.append); assert m is None
m, _ = C.tick(T0 + 31 * M, cache(T0), 3, 1200, {"since": T0}, s2.append); assert m and len(s2) == 1
# nothing ready -> no alarm
m, _ = C.tick(T0 + 99 * M, cache(T0), 0, 1200, {"since": T0}, s2.append); assert m is None
# never published (PC_BEAT_TS unset) -> silent, no double-send with #891
m, _ = C.tick(T0 + 99 * M, cache(T0), 3, None, {"since": T0}, s2.append); assert m is None and len(s2) == 1
# one shared decision: thresholds from config.toml, decide() delegates to progress_alarm.decide
import progress_alarm as P
assert (C.IDLE_MIN, C.AGAIN_H, C.BEAT_FRESH_S) == (30, 3, 600) and P._C.get("cloud_idle_min") == 30 and P._C.get("cloud_idle_again_h") == 3
a = C.decide(T0 + 31 * M, T0, 3, 1200, {"since": T0}); b = P.decide(T0 + 31 * M, T0, 3, {"since": T0}, min_=30, remind_h=3); assert a == b and a[0] == "send"
# a failing push never raises and the state is kept (no repeat storm, no failed run)
def boom(_): raise OSError("no url")
m, st3 = C.tick(T0 + 31 * M, cache(T0), 3, 1200, {"since": T0}, boom); assert m is None and st3.get("alarm_at")
# no secrets -> 'no secrets', exit 0, nothing sent
import subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))  # CI runs from the repo root; cwd=HERE so 'import progress_alarm' works
r = subprocess.run([sys.executable, os.path.join(HERE, "cloud_idle.py"), os.path.join(tempfile.mkdtemp(), "s.json")], cwd=HERE, capture_output=True, text=True, env={**os.environ, "CONSOLE_URL": "", "CONSOLE_PUSH_KEY": ""})
assert r.returncode == 0 and "no secrets" in r.stdout, (r.returncode, r.stdout, r.stderr)
# progress from a branch past the 20th still counts (no [:20] cap)
names = [f"lane/{i}" for i in range(30)]
def fake(path):
    if "/branches" in path: return [{"name": n} for n in names]
    if "/commits?sha=" in path: return [{"commit": {"committer": {"date": ts(T0 + 5 * M) if path.endswith("sha=lane/27&per_page=1") else "2020-01-01T00:00:00Z"}}}]
    if "labels=ready-for-agent" in path: return [{"body": "x"}]
    return []
C._gh = fake
ready, cc = C.gather("o/r"); assert ready == 1 and P.last_progress(cc) == T0 + 5 * M
print("ok")

# #1701: the PC beat publisher (pc_beat.py), writer mocked
import pc_beat as B
calls = []
def okw(r, n, v): calls.append((r, n, v)); return True, ""
st = B.tick(T0, {}, okw, "o/r"); assert calls == [("o/r", "PC_BEAT_TS", str(T0))] and not st["failing"]
st = B.tick(T0 + 299, st, okw, "o/r"); assert len(calls) == 1                      # not more often than every 5 min
st = B.tick(T0 + 300, st, okw, "o/r"); assert len(calls) == 2
logs = []
def badw(r, n, v): calls.append(1); raise OSError("403")                            # a failed write raises nothing
st = B.tick(T0 + 600, st, badw, "o/r", log=logs.append); assert st["failing"] and len(logs) == 1
st = B.tick(T0 + 900, st, badw, "o/r", log=logs.append); assert len(logs) == 1            # logged once per streak
st = B.tick(T0 + 1200, st, lambda r, n, v: (False, "rate limit"), "o/r", log=logs.append); assert len(logs) == 1
st = B.tick(T0 + 1500, st, okw, "o/r", log=logs.append); assert not st["failing"] and calls[-1][2] == str(T0 + 1500) and len(logs) == 2   # next beat tries again
assert B.repo({}) and "/" in B.repo({})                                               # repo from projects.toml, not hard-coded
# the beat the PC wrote makes cloud_idle see the PC alive; unset stays silent (both cases)
m, _ = C.tick(T0 + 31 * M, cache(T0), 3, (T0 + 31 * M) - (T0 + 30 * M), {"since": T0}, [].append); assert m is None
m, _ = C.tick(T0 + 31 * M, cache(T0), 3, None, {"since": T0}, [].append); assert m is None
print("test_cloud_idle ok")
