"""#3626: the STARVE (LANES IDLE) alarm counts only work that can start, reads a start seconds ago, and names the first blocker from runner.log.
Run: python3 tools/runner/test_starve_3626.py"""
import os, json, tempfile, time
from pathlib import Path
_runs = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = _runs; os.environ["OREN_TEST"] = "1"
import ready_hold as RH, runner as _R, lane_count as L, reason as RS, idle_kind as K, starts
_R.FACTORY_MAX = 100
RUNS = Path(_runs)

def iss(n, *labels, body=""): return {"number": n, "labels": ["ready-for-agent", "pack", *labels], "body": body, "createdAt": "2026-12-07T00:00:00Z"}
def running(n, body=""): return {"number": n, "labels": ["in-progress", "pack"], "body": body, "createdAt": "2026-12-07T00:00:00Z"}

# (1a) same-file hold: an issue naming a file an in-progress issue names is not startable work
sp = RH.split([running(3388, "touches tools/playlog.py"), iss(3392, body="edit tools/playlog.py please"), iss(3393, body="edit tools/other_thing.py")], [], max_core=1)
assert sp["startable"] == [3393] and sp["same_file"] == [3392], sp
assert "owner" in sp and "#3392 same_file" in RH.text(sp), RH.text(sp)
# (1b) parked at the model-start limit: not startable
starts._write(3388, {"count": starts.limit(), "parked": True}, RUNS)
sp = RH.split([iss(3388), iss(3517), iss(3518)], [], max_core=1)
assert sp["parked"] == [3388] and sp["startable"] == [3517, 3518], sp
starts._write(3517, {"count": starts.limit()}, RUNS)          # at the cap even before the park flag lands
assert RH.split([iss(3517)], [], max_core=1)["parked"] == [3517]
# (1c) plain ready issues keep the old shape (no new keys when unused)
assert RH.split([iss(1)], [], max_core=1) == {"startable": [1], "owner": [], "core": []}
# (1d) owner-held stays out of startable (the old rule)
assert RH.split([iss(2, "owner-merge")], [{"headRefName": "lane/2", "state": "OPEN", "body": ""}], max_core=1)["startable"] == []      # #4408: with an open PR

# (2) "working" is read from the start event: a start 3 s ago counts even with no lock file and no label yet
runs = Path(tempfile.mkdtemp(prefix="runs-lc-")); T = 1_800_000_000
assert L.recent_start(runs, T) is False and L.started_recent(runs, T) == set()
(runs / "stats.jsonl").write_text("\n".join(json.dumps(e) for e in [
    {"ts": T - 5000, "issue": 7, "event": "start"}, {"ts": T - 3, "issue": 3392, "event": "start"}, {"ts": T - 2, "issue": 8, "event": "worker_done"}]) + "\n", encoding="utf-8")
assert L.recent_start(runs, T) is True and L.started_recent(runs, T) == {3392}, L.started_recent(runs, T)
assert L.recent_start(runs, T + 400) is False and L.started_recent(runs, T + 400) == set()      # older than the 6 min window: not recent
# the alarm itself stays quiet after such a start
st = {"since": T - 3000}
assert K.check(st, 0, 2, 5, T, last_start=T) is None

# (3) the reason names the first blocker from runner.log (never "unknown" while the log has one)
def stamp(t): return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))
now = time.time(); rl = Path(tempfile.mkdtemp(prefix="runs-rl-"))
assert RS.log_blocker(rl, now) == ""                                  # no log: nothing to say
(rl / "runner.log").write_text("\n".join([
    f"{stamp(now - 40 * 60)} #5: not started: old thing (#843)",                                 # too old: never a reason
    f"{stamp(now - 300)} runner pass ok, nothing to say",
    f"{stamp(now - 200)} pass step open-pr skipped: GitHub read refused, retry in 900 s",       # the first blocker in the window
    f"{stamp(now - 100)} #9 waits for #4 (open blocker): not started, labels unchanged"]) + "\n", encoding="utf-8")
w = RS.log_blocker(rl, now)
assert "GitHub read refused" in w and "open-pr" in w, w
(rl / "runner.log").write_text(f"{stamp(now - 60)} pick #3388 refused: 10 model starts (cap 10); parked\n", encoding="utf-8")
assert "#3388 refused" in RS.log_blocker(rl, now)
(rl / "runner.log").write_text(f"{stamp(now - 60)} all quiet\n", encoding="utf-8")
assert RS.log_blocker(rl, now) == ""
# alarm_why falls back to it: no saved pass code, an empty fallback -> the log line, not ''
(rl / "runner.log").write_text(f"{stamp(now - 60)} pass step pr-wait skipped: GitHub read refused, retry in 60 s\n", encoding="utf-8")
assert "GitHub read refused" in RS.alarm_why(rl, "", now), RS.alarm_why(rl, "", now)
assert RS.alarm_why(rl, "given reason", now) == "given reason"       # an explicit reason still wins
msg = K.check({"since": 0}, 0, 2, 5, 11 * 60, why=RS.alarm_why(rl, "", now))
assert "unknown" not in msg and "GitHub read refused" in msg, msg
print("ok #3626")

# (4) a lane that was busy during the window restarts the clock: no 19-minute alarm for a 76 s gap (12 Dec false alert)
T0 = 1_800_000_000
st = {}
assert K.check(st, 0, 1, 5, T0) is None and st["since"] == T0                    # a tick sees the gap start
assert K.check(st, 0, 1, 5, T0 + 19 * 60, full_at=T0 + 12 * 60) is None, st    # but the lane was full at minute 12: only 7 min of idle since
assert K.check({"since": T0}, 0, 1, 5, T0 + 11 * 60) is not None                 # no busy sample: the same gap does alarm
assert K.check({"since": T0}, 0, 1, 5, T0 + 11 * 60, full_at=T0 + 9 * 60) is None   # busy 2 min ago: quiet
# the lane line writes the sample (working.json full_at) and the watchdog reads it back
rd = Path(tempfile.mkdtemp(prefix="runs-fa-"))
assert L.full_at(rd) == 0
L.write_working(rd, 100.0, [1, 2], full=True); assert L.full_at(rd) == 100.0
L.write_working(rd, 160.0, [], full=False); assert L.full_at(rd) == 100.0        # not full now: the last full minute stays
print("ok #3626 busy clock")
