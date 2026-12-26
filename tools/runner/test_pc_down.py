"""#3564 PC-off detection. Run: python3 tools/runner/test_pc_down.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys, time, json
sys.argv.append("--dry-run")
import pc_down as P, factory_journal as J, forecast as F, due as D, watchdog as W
from pathlib import Path
runs = Path(os.environ["RUNNER_RUNS"]); H = 3600
now = 1_800_000_000.0
P.IS_PC = True  # this fixture simulates a Windows factory, including in Linux CI

# 1) a 4 h old heartbeat: ONE pc_down event, none on the next start
(runs / "pc_heartbeat").write_text(str(int(now - 4 * H)))
gap = P.check(now)
assert gap == (now - 4 * H, now), gap
ev = J.read(event="pc_down", runs=runs)
assert len(ev) == 1 and ev[0]["detail"]["minutes"] == 240 and "PC asleep from" in ev[0]["detail"]["line"], ev
assert P.check(now + 60) is None and len(J.read(event="pc_down", runs=runs)) == 1   # next start: no second event
(runs / "pc_heartbeat").write_text(str(int(now - 4 * H)))                          # the same stamp seen again: still once
assert P.check(now + 120) is None and len(J.read(event="pc_down", runs=runs)) == 1
(runs / "pc_heartbeat").write_text(str(int(now + 120 - 5 * 60))); assert P.check(now + 120) is None   # 5 min: no event
assert P.load(runs) == [(now - 4 * H, now)]
gaps = P.load(runs)

# 2) an age alarm for a run that waited only because of the gap does not fire
mt = now - 4.5 * H                                   # run unchanged since 4.5 h ago; 4 h of it was the gap
al, lanes = W.stuck_runs([{"name": "run-7", "state": "live"}], {7: mt}, now, 2.0, {}, None, gaps=[])
assert al, "without the gap the old rule fires"
al, lanes = W.stuck_runs([{"name": "run-7", "state": "live"}], {7: mt}, now, 2.0, {}, None, gaps=gaps)
assert al == [] and lanes == [], al
assert P.up_age(mt, now, gaps) == 0.5 * H

# 3) governor pace with a 4 h down period = pace of the up hours only
hist = [{"at": now - 24 * H + i * H, "week": 10 + i * 0.5, "busy": 1} for i in range(0, 20)]   # 20 up hours (0..19), 0.5 pt/h while up
hist.append({"at": now, "week": 10 + 19 * 0.5, "busy": 0})                                       # then 4 h off: no change
pts, hours, _ = F.burned(hist, now, gaps=gaps)
assert abs(hours - 20) < 1e-9 and abs(pts / hours - 9.5 / 20) < 1e-9, (pts, hours)   # 24 h window minus the 4 h off
pts0, hours0, _ = F.burned(hist, now)
assert abs(pts0 / hours0 - 9.5 / 24) < 1e-9          # the old, diluted pace

# 4) a Due line inside the gap fires once with the words
d_in = now - 2 * H
assert P.missed_due(d_in, gaps) and not P.missed_due(now + H, gaps)
assert "missed during PC off" in D.comment_text("2026-12-11 17:00", missed=True) and "missed" not in D.comment_text("x")
assert D.reminded("2026-12-11 17:00", [{"body": D.comment_text("2026-12-11 17:00", missed=True)}])   # fires once

# 6) fresh governor reading is not 'unknown' only because of the gap
import pace
st = {"level": "ahead", "at": now - 4 * H - 60}
assert not pace.fresh(st, now, gaps=[]) and pace.fresh(st, now, gaps=gaps)
assert "adjusted" in P.note(gap)

# 8) the other timers do not count the gap (each with its own case; the gap is the 4 h before `now`)
import mergegap as MG, stuck as ST, console_mirror as CM, journal_events as JE, time
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
MG.R.APPROVER_FIRST = lambda pr, labels, log=None: ""; MG.R.APPROVER_STUCK = lambda pr, sha, issues: ""
pr = {"number": 1, "headRefName": "lane/1", "headRefOid": "a" * 40, "isDraft": False, "mergeable": "MERGEABLE", "autoMergeRequest": None, "labels": [],
      "statusCheckRollup": [{"conclusion": "SUCCESS", "status": "COMPLETED"}], "commits": [{"committedDate": iso(now - 7200)}],
      "comments": [{"body": "ok\nTEST: T0\nVERDICT: PASS", "createdAt": iso(now - 45 * 60), "author": {"login": "igalgerman"}}], "files": [{"path": "tools/x.py"}], "body": "Fixes #1", "updatedAt": iso(now - 45 * 60), "title": "t"}
assert MG.stalled([pr], now) == [], "idle PR wait: a PR reviewed 45 min ago, 40 of them PC off, is not due (30 min rule)"
assert ST._age_h({"at": iso(now - 5 * H)}, now) == 1, "owner card age: 5 h minus the 4 h gap"
sent = []; CM.QW._hc = lambda *a, **k: sent.append(a)
CM.alarm_if_stuck({"ok_at": now - 4 * H - 600}, True, now); assert sent == [], "console sync failed: 10 min of up time is not 30"
CM.alarm_if_stuck({"ok_at": now - 6 * H}, True, now); assert len(sent) == 1, "2 h of up time still alarms"
(runs / "mergegap_prs.json").write_text(json.dumps({"at": now - 60, "rows": [{"pr": 1, "n": 1, "since": now - 4.5 * H, "reason": "r", "who": "w"}]}))
assert f"waits {JE._wait(1800)}" in JE.prs_lines(runs, now)[0], JE.prs_lines(runs, now)
print("test_pc_down OK")

# 7) the console journal view is fed the gap as "PC off"
import journal_view as JV
v = JV.build(runs, now + 60, None, None, [])
assert v["pc_off"] == [{"from": int(now - 4 * H), "to": int(now), "label": "PC off"}], v["pc_off"]
print("test_pc_down console OK")

# 7b) more gaps than the console API takes (a PC that sleeps often): only the newest MAX_PC_OFF are sent, so the push is never refused (HTTP 400)
import re
js = (Path(__file__).resolve().parents[2] / "tools/console/console_part.js").read_text(encoding="utf-8")
cap = int(re.search(r"arr\(o\.pc_off,(\d+)\)", js).group(1))
assert JV.MAX_PC_OFF == cap, (JV.MAX_PC_OFF, cap)
many = [(now + 2 * H + i * 1800, now + 2 * H + i * 1800 + 900) for i in range(25)]   # 25 gaps of 15 min, oldest first
P._save(many, runs)
end = many[-1][1] + 60
v = JV.build(runs, end, None, None, [])
assert len(v["pc_off"]) == cap == 20, len(v["pc_off"])
assert [(g["from"], g["to"]) for g in v["pc_off"]] == [(int(a), int(b)) for a, b in many[-20:]], "the newest 20 are kept"
assert all(isinstance(g["from"], int) and g["to"] >= g["from"] and g["label"] == "PC off" for g in v["pc_off"])
print("test_pc_down cap OK")

# 9) #3651: a slow loop with the PC on records no gap; a real sleep still does; false gaps can be dropped
import tempfile
r2 = Path(tempfile.mkdtemp(prefix="runs-slow-")); t0 = 1_900_000_000.0
P.beat(t0, r2)
for i in range(1, 40):                                   # a 20 min loop: the beater beats every 30 s, no tick runs
    assert P.beat_guarded(t0 + 30 * i, r2)
assert P.check(t0 + 1200, r2, journal=False) is None and P.load(r2) == [], "slow loop, PC on: no gap"
P.beat(t0, r2)                                           # real sleep 15 min: the beater wakes first, must not hide it
assert P.beat_guarded(t0 + 900, r2) is False
assert P.check(t0 + 905, r2, journal=False) == (t0, t0 + 905) and P.load(r2) == [(t0, t0 + 905)], "real sleep: recorded"
assert P.drop(t0 + 100, t0 + 200, r2) == 1 and P.load(r2) == [] and P.drop(0, 1, r2) == 0
assert P.start_beater(interval=3600) is P.start_beater()  # idempotent
print("test_pc_down slow loop OK")


# 10) the same heartbeat gap on a server is an outage and leaves all timers on wall time.
P.IS_PC = False
P.beat(now - 4 * H, runs)
assert P.check(now, runs) == (now - 4 * H, now)
ev = J.read(event="watchdog_outage", runs=runs)
assert len(ev) == 1 and ev[0]["detail"]["minutes"] == 240, ev
assert "watchdog outage" in ev[0]["detail"]["line"].lower(), ev
assert "watchdog outage" in P.note(gap).lower() and "PC was off" not in P.note(gap)
assert P.check(now + 60, runs) is None
gaps = P.load(runs)
assert gaps == []  # the old PC history in this fixture is also irrelevant on a server
assert W.stuck_runs([{"name": "run-7", "state": "live"}], {7: mt}, now, 2.0, {}, None, gaps=gaps)[0]
assert ST._age_h({"at": iso(now - 5 * H)}, now) == 5
assert F.burned(hist, now, gaps=gaps)[1] == 24
assert JV.build(runs, now + 60, None, None, [])["pc_off"] == []
print("test_pc_down server outage OK")
