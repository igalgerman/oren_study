"""#5498: a stale or missing usage reading never leaves 0 lanes with ready work (week stop only), a 0 is recomputed soon after a fresh reading,
and 0 lanes with ready work alarms the orchestrator within 10 minutes with the reason. Run: python3 tools/runner/test_5498_zero_lanes.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-5498-"); os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import json, time
CLOCK = [1_800_000_000.0]
time.time = lambda: CLOCK[0]
import runner as r
import watchdog as W

now = CLOCK[0]
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def usage(at, week=20.0):
    return {"at": iso(at), "read_at": iso(at), "five_h_pct": 10.0, "five_h_reset": iso(at + 3600), "week_pct": week, "week_reset": iso(now + 4 * 86400)}

# 1. a stale or missing reading never gives 0 lanes (a previous 0 is not held); the week stop is the only exception
for u in (None, usage(now - 3600), {**usage(now), "week_pct": None}):
    g = r.governor(u, [], now, prev=0, stale_since=now - 60, ready=3)
    assert g["lanes"] >= 1 and not g.get("stop"), g
g = r.governor(usage(now - 3600, week=99.5), [], now, prev=0, stale_since=now - 60, ready=3)
assert g["stop"], g

# 2. with automatic lanes the pace brake is not applied to a stale decision
import pace
r.CFG["auto_lanes"] = True
far = {"level": "far", "diff": 10, "far": 7, "target": 10, "at": now, "brake_until": now + 1800}
(r.RUNS / "pace.json").write_text(json.dumps(far), encoding="utf-8")
for u in (None, {**usage(now), "week_pct": None}):
    g = r.pace_step(r.governor(u, [], now, prev=1, ready=3), now)
    assert g["lanes"] >= 1 and not g.get("pace_brake"), g
assert r.pace_step({"lanes": 1, "stop": False, "why": "w"}, now)["lanes"] == 0      # a fresh decision is still braked

# 3. a 0 is recomputed within a few minutes of a fresh reading (the PC wake is #3564's own rule)
brake = {"lanes": 0, "stop": False, "pace_brake": True, "pace": {"brake_until": now + 1800}, "at": now - 240}
assert W.gov_stale(brake, now, startable=3, read_at=now - 30)
assert not W.gov_stale(brake, now, startable=3, read_at=now - 300), "no reading since the decision"
assert not W.gov_stale({**brake, "at": now - 60}, now, startable=3, read_at=now - 30), "not at every tick"
assert not W.gov_stale({**brake, "lanes": 2, "pace_brake": False}, now, startable=3, read_at=now - 30)

# 4. 0 lanes with ready work: ONE alarm to the orchestrator within 10 minutes, naming the reason
sent = []
W.alarm = lambda rule, subject, text, *a, **k: sent.append((rule, text))
W.log = lambda *a: None
r.LOCAL_LANES = 0
r.ready_count = lambda issues: 3
def gov(**d): (r.RUNS / "governor.json").write_text(json.dumps({"at": CLOCK[0], "stop": False, "why": "w", **d}), encoding="utf-8")
def minutes(n):
    for _ in range(n):
        CLOCK[0] += 60; W.zero_lanes_tick([], CLOCK[0])
gov(lanes=0, pace_brake=True, pace={"brake_until": now + 3600})
minutes(4); assert not sent, sent
minutes(6); assert sent and sent[0][0] == "ZERO-LANES" and "pace brake" in sent[0][1], sent
sent.clear(); gov(lanes=1); minutes(1); gov(lanes=0); minutes(3); assert not sent, "a new 0 starts a new clock"
r.ready_count = lambda issues: 0
minutes(10); assert not sent, "no ready work: no alarm"
import alerts, alarm_names
assert "ZERO-LANES" in alerts.INSTANT_RULES and "ZERO-LANES" in alarm_names.RULE_HE
print("ok")
