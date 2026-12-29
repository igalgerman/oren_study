"""#4124: a cloud session that got a message (remote.send, however it was sent) and has not written its RESULT counts as working in the one lane count
(lane_count.counted -> startup state, lane line, panel's working.json); it stops counting on a RESULT comment or after HAND_SEND_S. Fakes only.
Run: python3 tools/runner/test_4124_hand_send.py"""
import os, tempfile, json, sys
os.environ["RUNNER_RUNS"] = RUNS = tempfile.mkdtemp(prefix="runs-4124-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lane_count as L, remote as R

T = 1_800_000_000.0
iss = lambda n, *lb: {"number": n, "labels": list(lb)}
issues = [iss(41), iss(42, "in-progress")]               # 41: no in-progress label, no runner run: only a hand message works it
runs = Path(RUNS)
# a session of issue 41 was saved by its original run (.runs/41/remote.json)
(runs / "41").mkdir(); (runs / "41" / "remote.json").write_text(json.dumps({"session": "session_abc"}))

assert L.counted(issues, runs, T, None, off_lane=lambda n: False, canary_slot=False) == [42], "before any message: only the labelled lane"
# 1. remote.send by session id only (nobody passes n): the issue is found from the saved session; the send counts
ok = lambda cmd, **k: (0, json.dumps({"ok": True}))
import time as _t
real_time = _t.time; _t.time = lambda: T
try: assert R.send("session_abc", "fix round: points ...", run=ok) == {"ok": True, "error": ""}
finally: _t.time = real_time
assert L.counted(issues, runs, T + 60, None, off_lane=lambda n: False, canary_slot=False) == [41, 42], "a hand-sent session counts as working"
loc, cl = L.split(runs, [41, 42], L.fix_rounds(runs, T + 60)); assert cl == 1, "it is a cloud worker"
# 2. a failed send marks nothing; an unknown session marks nothing
fail = lambda cmd, **k: (1, "boom")
R.send("session_abc", "again", n=43, run=fail); assert 43 not in L.fix_rounds(runs, T + 60)
real_time = _t.time; _t.time = lambda: T
try: R.send("session_unknown", "x", run=ok)
finally: _t.time = real_time
assert L.fix_rounds(runs, T + 60) == {41}, L.fix_rounds(runs, T + 60)
# 3. stops on RESULT: the sweep reads the issue's comments; a RESULT line written after the message ends it, an older one or none does not
cm = {41: [{"body": "RESULT: DONE old run", "createdAt": "2027-01-01T00:00:00Z"}]}
iso = lambda t: __import__("datetime").datetime.fromtimestamp(t, __import__("datetime").timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
cm[41][0]["createdAt"] = iso(T - 3600)
assert L.sweep_hand_sends(runs, T + 120, lambda n: cm.get(n)) == [] and 41 in L.fix_rounds(runs, T + 120), "an older RESULT is not this round's"
assert L.sweep_hand_sends(runs, T + 130, lambda n: None) == [] and 41 in L.fix_rounds(runs, T + 130), "unreadable comments: keeps counting"
ME = {"login": "oren-study-bot[bot]"}
cm[41].append({"author": {"login": "someone-else"}, "body": "RESULT: DONE", "createdAt": iso(T + 500)})   # #5924: not a trusted author
assert L.sweep_hand_sends(runs, T + 550, lambda n: cm.get(n)) == [] and 41 in L.fix_rounds(runs, T + 550)
cm[41].append({"author": ME, "body": "working...\nRESULT: DONE https://github.com/x/y/pull/9", "createdAt": iso(T + 600)})
assert L.sweep_hand_sends(runs, T + 700, lambda n: cm.get(n)) == [41]
assert L.counted(issues, runs, T + 700, None, off_lane=lambda n: False, canary_slot=False) == [42], "RESULT: no longer counted"
# 4. bounded time: no RESULT ever -> stops after HAND_SEND_S
real_time = _t.time; _t.time = lambda: T + 5000
try: R.send("session_abc", "once more", run=ok)
finally: _t.time = real_time
assert 41 in L.fix_rounds(runs, T + 5000 + L.HAND_SEND_S - 5) and 41 not in L.fix_rounds(runs, T + 5000 + L.HAND_SEND_S + 5), "bounded"
# 5. the one working count of the lane line: tick writes working.json with the hand-sent issue (the panel reads it)
logs = []
(runs / "governor.json").write_text(json.dumps({"lanes": 3}))
real_time = _t.time; _t.time = lambda: T + 5090
try: R.send("session_abc", "and again", run=ok)
finally: _t.time = real_time
L.tick(T + 5100, issues, runs, logs.append, lambda *a, **k: None)
w = json.loads((runs / "working.json").read_text()); assert 41 in w["nums"] if "nums" in w else 41 in w.get("labels", []), w
assert "#41" in logs[-1], logs[-1]
print("ok test_4124_hand_send")
# 6. the watchdog step drops the mark of a session whose RESULT is out (throttled to 5 min, only while a mark exists)
import watchdog as W
logged = []; W.log = lambda t, *a, **k: logged.append(t); W.R.RUNS = runs
L.note_send(runs, 41, T + 9000)
assert W._hand_sweep(L, now=T + 9100, comments_of=lambda n: [{"body": "still going", "createdAt": iso(T + 9050)}]) == [] and 41 in L.fix_rounds(runs, T + 9100)
assert W._hand_sweep(L, now=T + 9200, comments_of=lambda n: 1 / 0) == [], "throttled"
assert W._hand_sweep(L, now=T + 9500, comments_of=lambda n: [{"author": {"login": "oren-study-bot[bot]"}, "body": "RESULT: STUCK nothing", "createdAt": iso(T + 9400)}]) == [41] and 41 not in L.fix_rounds(runs, T + 9500)
assert any("#4124" in t for t in logged), logged
print("ok test_4124_watchdog_sweep")
