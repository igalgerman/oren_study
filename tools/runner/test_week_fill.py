"""#3121 week fill: forecast under target + no startable work -> the orchestrator creates work; the forecast under target 2 checks in a row -> one alarm with the reason.
Fake clock, fake sends. Run: python3 tools/runner/test_week_fill.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
import week_fill as W

M = 60; T0 = 1_800_000_000
UNDER = {"recent": 91.0, "target": 100.0}
OK = {"recent": 100.5, "target": 100.0}
class Fake:
    def __init__(s): s.fill, s.alarm, s.log, s.st = [], [], [], {}
    def go(s, mins, fc=UNDER, startable=0, allowed=3, why="", running=0):
        return W.tick(T0 + mins * M, fc, startable, allowed, s.st, s.fill.append, s.alarm.append, why=why, running=running, log=s.log.append)

# --- the reported line: forecast now, startable count, work created
assert W.line(UNDER, 0, 3, 0) == "forecast 91% (target 100%), startable 0 of 3 allowed lanes, work created 0", W.line(UNDER, 0, 3, 0)
assert W.line(None, 2, 3, 1).startswith("forecast unknown")

# --- starved (startable < allowed) and under target: nothing before 30 min, ONE fill request at 30 min
f = Fake()
f.go(0); f.go(15); f.go(29)
assert not f.fill, f.fill
f.go(30)
assert len(f.fill) == 1, f.fill
m = f.fill[0]
assert "WEEK FILL" in m and "forecast 91% (target 100%), startable 0 of 3 allowed lanes" in m and "created" in m, m
assert "owner" in m.lower() and "Acceptance" in m, m           # preferences + gates are named; owner only for risk
# not again at once; again after the repeat time while still starved
f.go(45); f.go(75)
assert len(f.fill) == 1
f.go(30 + W.FILL_EVERY_MIN)
assert len(f.fill) == 2

# --- enough startable work (>= allowed lanes) or forecast at target: no fill, the 30-min clock restarts
for kw in ({"startable": 3}, {"fc": OK}, {"fc": None}, {"allowed": 0}):
    g = Fake(); g.go(0, **kw); g.go(60, **kw); g.go(120, **kw)
    assert not g.fill, (kw, g.fill)
g = Fake(); g.go(0); g.go(20); g.go(25, startable=3); g.go(40); g.go(54)     # starved again from minute 40: not yet 30 min
assert not g.fill, g.fill

# --- ONE alarm when the forecast is under target 2 checks in a row, with the reason; none for a single check
a = Fake(); a.go(0, startable=3, allowed=3, running=3, why="lanes"); assert not a.alarm
a.go(14, startable=3, allowed=3, why="lanes"); assert not a.alarm        # same check window: not a second check
a.go(15, startable=3, allowed=3, why="lanes"); assert len(a.alarm) == 1, a.alarm
t = a.alarm[0]; assert "forecast 91% (target 100%)" in t and "startable 3 of 3" in t and "lanes" in t, t
a.go(30, startable=3, allowed=3, why="lanes"); a.go(60, startable=3, allowed=3, why="lanes"); assert len(a.alarm) == 1      # no repeat inside the repeat time
a.go(15 + W.ALARM_EVERY_H * 60, startable=3, allowed=3, why="lanes"); assert len(a.alarm) == 2
# a good forecast between two bad ones resets the count
b = Fake(); b.go(0); b.go(15, fc=OK); b.go(30)
assert not b.alarm, b.alarm
# the reason is named: no startable work says so; the governor's holding says so
c = Fake(); c.go(0); c.go(15)
assert "no startable work" in c.alarm[0], c.alarm
d = Fake(); d.go(0, startable=5, allowed=1, why="governor holds 1 lane (rule x)"); d.go(15, startable=5, allowed=1, why="governor holds 1 lane (rule x)")
assert "governor holds 1 lane (rule x)" in d.alarm[0], d.alarm
# recovered: one short line, the count restarts
c.go(40, fc=OK); assert len(c.alarm) == 2 and c.alarm[1].startswith("week fill: forecast back"), c.alarm

# --- work created = the startable count now minus the count when the request went out (never negative)
e = Fake(); e.go(0); e.go(30); assert len(e.fill) == 1
e.go(45, startable=2, allowed=3)
assert e.st["created"] == 2, e.st
assert any("work created 2" in l for l in e.log), e.log

# --- the startable count is the watchdog's one count: a thin wrapper over progress_alarm.startable_count (#3044; #3118 unifies it)
import progress_alarm as PA
assert W.startable_count is PA.startable_count

# --- state survives a restart (plain dict, json)
import json; json.dumps(f.st)
print("OK week_fill")
