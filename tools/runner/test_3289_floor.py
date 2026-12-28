"""#3289: the governor never allows 0 lanes except a pace brake (at most 1 h) or the safety stop; a used-up day budget gives 1; a core ready count of 0
while the queue has work still gives 1; an idle 0 is recomputed at once; an owner order stays within the budget; every 0 says why and until when.
Run: python3 tools/runner/test_3289_floor.py (CI only)"""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-3289-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys, json, time; sys.argv.append("--dry-run")
CLOCK = [1_800_000_000.0]      # #3560: code that reads time.time() itself (not the `now` it is given) sees the same pinned clock
time.time = lambda: CLOCK[0]
import runner as r
import gov_rules as G
import watchdog as W

H = 3600
now = CLOCK[0]      # #3560: a fixed clock (a Friday, 08:00 UTC): the test no longer depends on the hour it runs; section 6 walks every hour of every weekday
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def reset_runs():
    for f in ("usage.json", "usage_hist.jsonl", "governor.json", "override.json", "gov_rules.json", "pace.json"): (r.RUNS / f).unlink(missing_ok=True)
r.CFG["auto_lanes"] = True
r.CFG["week_shape"] = {"fri_sat_bonus": 0}      # #3527: the weekday weight (#3501) must not change the plan here: the test passes on every day
r.owner_margin = lambda *a, **k: (lambda x, y: 0.0)      # #3554: the busy-day points kept for the owner (#2875) are Friday/Saturday only: without this the test fails on those days
r.credit_step = lambda gv, *a, **k: gv
r.tell_orchestrator = r.log_line = lambda *a, **k: None

# a day whose budget is used up (room <= 0): today's use is above the soft limit
def used_up_pass(ready, waiting=None, at=now):      # #3902: `at`, not a second `now` shadowing the module one
    reset_runs()
    reset = at + 3.5 * 86400      # day start = 12 h ago (not exactly now: float rounding made the pace day flip, so the test failed at some times of day)
    (r.RUNS / "usage.json").write_text(json.dumps({"five_h_pct": None, "week_pct": 60.0, "at": iso(at - 30), "week_reset": iso(reset)}))
    hist = [{"at": at - 20 * H, "week": 30.0, "busy": 2, "stages": 0}, {"at": at - 2 * H, "week": 30.0, "busy": 2, "stages": 0}]
    (r.RUNS / "usage_hist.jsonl").write_text("".join(json.dumps(x) + "\n" for x in hist), encoding="utf-8")
    kw = {} if waiting is None else {"waiting": waiting}
    return r.governor_pass(2, now=at, ready=ready, models={"sonnet": 2}, **kw)

# 1. daily budget exhausted + startable issues -> 1 lane, never 0; no model / effort change from the pressure
g = used_up_pass(ready=5)
assert g["lanes"] >= 1 and not g.get("stop"), g
assert not g.get("shift"), g      # budget pressure lowers lanes only, never the model or the reviewer effort

# 2. core ready count 0 while the queue has ready-for-agent issues / PRs waiting -> still 1
g = used_up_pass(ready=0, waiting=4)
assert g["lanes"] == 1 and not g.get("stop"), g
assert r.floor_clamp({"lanes": 0, "stop": False, "why": "w"}, 0, waiting=3)["lanes"] == 1
assert r.floor_clamp({"lanes": 0, "stop": False, "why": "w"}, None, waiting=3)["lanes"] == 1
nothing = {"lanes": 0, "stop": False, "why": "w"}
assert r.floor_clamp(nothing, 0, waiting=0) == nothing and r.floor_clamp(nothing, 0) == nothing      # truly nothing waiting: nothing to start

# 3. a pace brake: 0 for at most 1 h, with the reason and the until time; the safety stop: 0 with reason and until
bu = now + 1800
brake = {"lanes": 0, "stop": False, "pace_brake": True, "rule": "pace brake", "why": "pace brake: far ahead", "pace": {"brake_until": bu}}
assert r.floor_clamp(brake, 9, waiting=9) == brake
line = r.decision_line(brake, 0, now)
assert line.startswith("0 lanes") and "0 lanes because pace brake" in line and "until" in line, line
assert r.zero_note(brake, now)["until"] == bu and bu - now <= 3600
stop = {"lanes": 0, "stop": True, "why": "week 99% over the stop"}
sl = r.decision_line(stop, 0, now)
assert "safety stop" in sl and "until the stop moves" in sl, sl
assert "until" in r.zero_note(stop, now)["text"] and r.zero_note({"lanes": 2}, now) is None
assert "NO REASON" in r.decision_line({"lanes": 0, "stop": False, "why": "x"}, 0, now)      # a 0 with neither brake nor stop is shown as the bug it is
import governor as GL
assert "until 12:00" in GL.plain(GL.change(2, 0, "pace brake", now, "until 12:00")), GL.plain(GL.change(2, 0, "pace brake", now, "until 12:00"))

# 4. a cache that says 0 lanes with no stop / brake while something is startable is stale at once
fresh = {"lanes": 0, "stop": False, "at": now - 60}
assert W.gov_stale(fresh, now, startable=2) and not W.gov_stale(fresh, now) and not W.gov_stale(fresh, now, startable=0)
assert not W.gov_stale({**fresh, "lanes": 1}, now, startable=2)
assert not W.gov_stale({**fresh, "stop": True}, now, startable=2)
assert not W.gov_stale({**fresh, "pace_brake": True, "pace": {"brake_until": bu}}, now, startable=2)

# 5. A new owner boost keeps the budget floor when ready work returns.
st, rule, _ = G.add_rule(G.load(r.RUNS), "boost", 2, 3, "test", G.OWNER, now, quote="two lanes")
assert rule
order, = G.owner_orders(st, now + 1)
out = r.decide_lanes({"lanes": 1, "stop": False}, {"lanes": 0, "lane_changed_at": now}, order, now + 1)
assert out["lanes"] == 1, out
# An empty queue can leave 0 lanes on a used-up day. A new task gets the budget floor.
idle = used_up_pass(ready=0)
assert idle["lanes"] == 0, idle
(r.RUNS / "governor.json").write_text(json.dumps({**idle, "at": now}))
assert W.gov_stale({**idle, "at": now}, now + 300, startable=1)
assert r.governor_pass(2, now=now + 300, ready=1)["lanes"] == 1
assert not W.gov_stale({**idle, "at": now, "owner_lanes": 0}, now + 300, startable=1)

# 6. #3560: the same used-up-day pass at every hour (also :00 and :45) of every weekday: always 1 lane, never 0, never 2 (a 24 x 7 x 3 walk of the clock)
bad = []
for day in range(7):
    for hour in range(24):
        for minute in (0, 30, 45):
            t = now + day * 86400 + hour * H + minute * 60
            CLOCK[0] = t
            g = used_up_pass(ready=0, waiting=4, at=t)
            if g["lanes"] != 1 or g.get("stop"): bad.append((time.strftime("%a %H:%M", time.gmtime(t)), g["lanes"], g.get("rule")))
CLOCK[0] = now
assert not bad, f"{len(bad)} clock times break the floor: {bad[:6]}"
print("ok")
