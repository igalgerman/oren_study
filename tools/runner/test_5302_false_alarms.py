"""#5302 (batch #5171, #5263): the watchdog's false and repeated idle alarms. Run: python3 tools/runner/test_5302_false_alarms.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json
from pathlib import Path
import watchdog as W, runner as R, idle_kind, lane_count, reason

NOW = 1_800_000_000.0
RUNS = R.RUNS

# ---- #5263: a zero reading between two alarm ticks restarts the idle clock
w = Path(tempfile.mkdtemp())
lane_count.write_working(w, NOW + 60, [], ready=[5])
assert lane_count.full_at(w) == 0, "startable work: the episode goes on"
lane_count.write_working(w, NOW + 300, [], ready=[])          # nothing startable between two ticks
lane_count.write_working(w, NOW + 330, [], ready=[5, 7])
assert lane_count.full_at(w) == NOW + 300, lane_count.full_at(w)
lane_count.write_working(w, NOW + 360, None)                  # an unknown reading is not a zero reading
assert lane_count.full_at(w) == NOW + 300
st = {}
assert idle_kind.check(st, 0, 2, 2, NOW) is None
assert idle_kind.check(st, 0, 2, 2, NOW + 11 * 60, full_at=lane_count.full_at(w), names=[5, 7]) is None, "the clock restarted at NOW+300"
msg = idle_kind.check(st, 0, 2, 2, NOW + 16 * 60, full_at=lane_count.full_at(w), names=[5, 7])
assert msg and "for 11 min (#5, #7)" in msg, msg
print("ok #5263 the zero reading restarts the clock; the alarm names the tasks")

# the saved pass reason is left out when it is about other tasks only
rr = Path(tempfile.mkdtemp())
(rr / "pass.json").write_text(json.dumps({"at": NOW, "code": "PR-WAIT", "issues": [11]}), encoding="utf-8")
assert "#11" in reason.alarm_why(rr, now=NOW, startable=[11, 12])
assert "PR-WAIT" not in reason.alarm_why(rr, now=NOW, startable=[5])
print("ok #5263 the reason never names only other tasks")

# the watchdog's idle_tick: names come from the same count; a task the start gate holds is not counted
sent = []
W.alarm = lambda *a, **k: sent.append(a); W.gh_stale_tick = lambda *a, **k: False; W.woke_at = lambda: 0
W.live_idle_full = lambda: (2, 0, 3, {}, [5, 7]); R.governor_now = lambda *a, **k: {"lanes": 3}
lane_count.started_recent = lambda *a, **k: []; lane_count.recent_start = lambda *a, **k: False
__import__("pass_times").stuck_step = lambda *a: ""
(RUNS / "pass.json").write_text(json.dumps({"at": NOW, "code": "START-GATE", "issues": [7]}), encoding="utf-8")
W.idle_tick(NOW); W.idle_tick(NOW + 11 * 60)
starve = [a for a in sent if a[0] == "STARVE"]
assert len(starve) == 1 and "1 startable" in starve[0][2] and "(#5)" in starve[0][2] and "#7" not in starve[0][2], sent
print("ok #5263 idle_tick names the startable tasks only")

# ---- #5171: an alarm that alarm() suppresses (after a reload or restart) goes nowhere else
ran = []
R.run = lambda cmd, *a, **k: ran.append(cmd) or (0, "")
W.alarm = lambda *a, **k: "suppressed"
(RUNS / "idle_alarm.json").unlink()
W.idle_tick(NOW); W.idle_tick(NOW + 11 * 60)
assert json.loads((RUNS / "idle_alarm.json").read_text(encoding="utf-8")).get("alarmed"), "the STARVE alarm was raised"
W._alarm["last"] = 0; W._alarm["sent"] = {}      # what a reload forgets
W.alarms_once = lambda now: [("lanes", "a lane is free")]; W.idle_tick = lambda *a: None
for name in ("nightly_ci_tick",): setattr(W, name, lambda *a: None)
W.alarm_tick()
assert not [c for c in ran if "slack" in " ".join(map(str, c)).lower()], ran
import inspect
assert "push_idle" not in Path(W.__file__).read_text(encoding="utf-8"), "#5270 removed the Dot push: only alarm() sends, and it dedupes on disk"
print("ok #5171 nothing is sent besides alarm()")
