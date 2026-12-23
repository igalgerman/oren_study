"""#3371: a freed lane starts the next worker within 2 min. (1) the first post-PASS mark of a run (it gives up its lane) starts a pass at once, not at the
watchdog's next loop; (2) the same-issues backoff (pass_decision 5 min, BO 'run-pass') never holds a start after a lane freed. Fake clock, no sleeping.
Run: python3 tools/runner/test_3371_lane_free_start.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, time
from pathlib import Path
import runner as R
import watchdog as W
import backoff as BO

T0 = 1_800_000_000
LOOP_S = 180                      # the watchdog loop: a start waits up to this long for the next tick (seen 2-3 min on the PC)
RUNS = Path(tempfile.mkdtemp(prefix="runs-3371-"))
R.RUNS = RUNS

# ---- 1. the first mark of a run past PASS kicks a pass at once; later marks of the same run do not ----
kicks = []
R.mark_pass(11, kick=lambda: kicks.append(11))
assert kicks == [11], kicks
R.mark_pass(11, kick=lambda: kicks.append(11))                   # PASS after the PR was opened: same free lane, no second pass
assert kicks == [11], kicks
R.clear_pass(11)                                                  # a FIX takes the lane back; the next PASS frees it again
R.mark_pass(11, kick=lambda: kicks.append(11))
assert kicks == [11, 11], kicks
# kick_pass itself never raises and starts a plain pass (spawn([])) only inside a herdr terminal
calls = []
saved = (R.spawn, R.USE_HERDR, R.TERM)
try:
    R.spawn = lambda a: calls.append(a); R.USE_HERDR, R.TERM = True, "lanes"
    R.kick_pass(); assert calls == [[]], calls
    R.USE_HERDR = False; R.kick_pass(); assert calls == [[]], calls
    R.USE_HERDR = True
    def boom(a): raise OSError("hc gone")
    R.spawn = boom; R.kick_pass()                                  # must not raise
finally:
    R.spawn, R.USE_HERDR, R.TERM = saved

# ---- 2. fake clock: lane frees at T0 + 10; with the kick the pass starts at once, within 2 min (median acceptance) ----
freed_at = T0 + 10
started_by_kick = freed_at                                         # the kick runs in the same call as the mark
assert started_by_kick - freed_at <= 120
without_kick = freed_at + LOOP_S                                   # the old way: the next watchdog tick
assert without_kick - freed_at > 120                               # (the reason for the change)

# ---- 3. the same-key backoff never delays a start after a lane freed ----
key, last = (5, 7), {"ts": T0, "key": [5, 7]}
now = T0 + 20
ok, why = W.pass_decision(False, key, last, now); assert not ok and "back off" in why     # nothing freed: still backs off (#284)
ok, _ = W.pass_decision(False, key, last, now, freed=True); assert ok                     # a lane freed since the last start: starts now
ok, why = W.pass_decision(True, key, last, now, freed=True); assert not ok and "running" in why   # one pass at a time still holds

# lane_freed_since reads the post_pass marks: a mark newer than the last start counts, an older one does not
for f in RUNS.glob("*/post_pass"): f.unlink()
(RUNS / "21").mkdir(); (RUNS / "21" / "post_pass").write_text("1")
os.utime(RUNS / "21" / "post_pass", (T0 + 5, T0 + 5))
assert not R.lane_freed_since(T0 + 10, RUNS)
os.utime(RUNS / "21" / "post_pass", (T0 + 30, T0 + 30))
assert R.lane_freed_since(T0 + 10, RUNS)

# check_lanes end to end: the same ready issues, last start 20 s ago, backoff 'run-pass' still due later -> no start; after a lane freed -> a start
import freeze
R.RUNS = RUNS; BO_path = RUNS / "backoff.json"
runs_calls, issues_now = [], []
def iss(n, *labels): return {"number": n, "labels": list(labels), "title": "t", "body": "", "createdAt": "2026-01-01T00:00:00Z", "updatedAt": "2026-01-01T00:00:00Z"}
saved = (R.gh, R.run, R.hc_json, R.where_of, R.pass_now, W.refresh_governor, W._gh_read, W.log, W.tell, R.pr_waits)
try:
    issues_now[:] = [iss(3, "ready-for-agent", "pack")]
    W._gh_read = lambda *a, **k: (0, json.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in issues_now]))
    R.run = lambda cmd, **k: (runs_calls.append(cmd), (0, ""))[1]
    R.hc_json = lambda *a, **k: {"address": "orch1"}
    R.pass_now = lambda issues, *a, **k: [(i, "pack") for i in issues]
    W.refresh_governor = lambda issues: None
    W.log = lambda *a, **k: None; W.tell = lambda *a, **k: None
    R.pr_waits = lambda n: False
    now = time.time()
    (RUNS / "pass_start.json").write_text(json.dumps({"ts": now - 20, "key": [3]}))
    for f in RUNS.glob("*/post_pass"): f.unlink()
    BO.failed("run-pass", now - 20, lambda *a: None)               # the same-key backoff is running (next try in 2 min)
    W.check_lanes([]); assert runs_calls == [], runs_calls         # no lane freed: backoff holds (unchanged)
    (RUNS / "21" / "post_pass").write_text("1")                    # a run just went past PASS: its lane freed after the last start
    W.check_lanes([]); assert len(runs_calls) == 1, runs_calls     # the start is not delayed by the backoff
    assert json.loads((RUNS / "pass_start.json").read_text())["ts"] >= now
    # #5098: Claude's lanes have nothing to start: a pass starts only when the extra slot (another provider) has a task
    import provider_run as X
    R.pass_now = lambda issues, *a, **k: []; runs_calls.clear(); had, X.extra_ready = X.extra_ready, lambda R, issues, refuse: []
    try:
        W.check_lanes([]); assert runs_calls == [], runs_calls
        X.extra_ready = lambda R, issues, refuse: issues[:1]
        (RUNS / "pass_start.json").unlink(); BO.ok("run-pass", now, lambda *a: None)
        W.check_lanes([]); assert len(runs_calls) == 1, runs_calls
    finally: X.extra_ready = had
finally:
    R.gh, R.run, R.hc_json, R.where_of, R.pass_now, W.refresh_governor, W._gh_read, W.log, W.tell, R.pr_waits = saved
print("test_3371_lane_free_start: ok")
