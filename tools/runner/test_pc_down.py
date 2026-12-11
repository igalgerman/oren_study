"""#3564 PC-off detection. Run: python3 tools/runner/test_pc_down.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys, time, json
sys.argv.append("--dry-run")
import pc_down as P, factory_journal as J, forecast as F, due as D, watchdog as W
from pathlib import Path
runs = Path(os.environ["RUNNER_RUNS"]); H = 3600
now = 1_800_000_000.0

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

# 5) the console timeline shows the gap as PC off
samples = [{"at": now - 5 * H, "week": 1}, {"at": now - 3 * H, "week": None}, {"at": now - 1 * H, "week": None}, {"at": now + 60, "week": 2}]
t = P.timeline(samples, gaps)
assert [r.get("label") for r in t].count("PC off") == 1 and len(t) == 3 and t[1]["to"] == now, t

# 6) fresh governor reading is not 'unknown' only because of the gap
import pace
st = {"level": "ahead", "at": now - 4 * H - 60}
assert not pace.fresh(st, now, gaps=[]) and pace.fresh(st, now, gaps=gaps)
assert "adjusted" in P.note(gap)
print("test_pc_down OK")

# 7) the console journal view is fed the gap as "PC off"
import journal_view as JV
v = JV.build(runs, now + 60, None, None, [])
assert v["pc_off"] == [{"from": int(now - 4 * H), "to": int(now), "label": "PC off"}], v["pc_off"]
print("test_pc_down console OK")
