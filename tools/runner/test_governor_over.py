# #2461: running above allowed alarm, burn by role, version stamp, no-expiry cap. python3 tools/runner/test_governor_over.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys, json, re
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.argv.append("--dry-run")
import governor as G
import runner as R

T = 1_800_000_000.0; M = 60
labels = [11, 12, 13, 14, 15]

# 1) allowed 1, running 5: silent before 15 min, then ONE alarm with the list, then once per period
st = {}
a, st = G.over_alarm(1, 5, labels, 0, st, T); assert a is None
a, st = G.over_alarm(1, 5, labels, 0, st, T + 14 * M); assert a is None
a, st = G.over_alarm(1, 5, labels, 0, st, T + 16 * M)
assert a and "allowed 1" in a and "running 5" in a and all(f"#{n}" in a for n in labels) and "$" not in a, a
a2, st = G.over_alarm(1, 5, labels, 0, st, T + 20 * M); assert a2 is None            # same period: no second alarm
a3, st = G.over_alarm(1, 5, labels, 0, st, T + 16 * M + G.OVER_EVERY_S + 1); assert a3                  # next period: again
# back within allowed: the clock resets
a, st = G.over_alarm(1, 1, [11], 0, st, T + 100 * M); assert a is None and "since" not in st
a, st = G.over_alarm(1, 5, labels, 0, st, T + 101 * M); a, st = G.over_alarm(1, 5, labels, 0, st, T + 110 * M); assert a is None   # restarted from zero
# express runs in use are extra lanes: allowed 1 + 3 express in use = 4 allowed in total, running 4 is fine, 5 is not
a, st = G.over_alarm(1, 4, labels[:4], 3, {}, T); a, st = G.over_alarm(1, 4, labels[:4], 3, st, T + 30 * M); assert a is None
a, st = G.over_alarm(1, 5, labels, 3, {}, T); a, st = G.over_alarm(1, 5, labels, 3, st, T + 30 * M); assert a and "extra" in a, a
# express lanes in use never exceed the express_lanes limit
assert G.extra_in_use({"new": 1, "review": 0, "fix": 0, "express": 9}, 4) == 4 and G.extra_in_use({"express": 2}, 4) == 2 and G.extra_in_use({}, 4) == 0

# 2) the decision log: burn by role (% of week), express in running, the P0 rule field
rows = [{"entity": "#5 worker", "week_pct": 1.2}, {"entity": "#6 worker", "week_pct": 0.8}, {"entity": "#5 reviewer", "week_pct": 0.5},
        {"entity": "orchestrator", "week_pct": 0.7}, {"entity": "inspector/sub:x", "week_pct": 0.1}, {"entity": "#7 tester", "week_pct": None}]
b = G.burn_by_role(rows); assert b == {"worker": 2.0, "reviewer": 0.5, "orchestrator": 0.7, "inspector": 0.1, "tester": 0.0}, b
gv = {"lanes": 1, "stop": False, "week_pct": 10, "hours": 100, "formula_lanes": 1, "why": "x", "rule": "auto lanes"}
run = {"labels": [1, 2, 3], "types": {"new": 1, "review": 0, "fix": 0, "express": 2}}
r = G.entry(gv, T, run, None, burn=b, express_lanes=4)
assert r["burn_by_role"] == b and r["running"] == 3 and r["over_p0"] == {"extra": 2, "of": 4, "labels": [1, 2, 3]} or r["over_p0"]["extra"] == 2, r
txt = G.plain(r)
assert "burn by role" in txt and "worker 2.0%" in txt and "over allowed by P0 rule: 2 of the 4 extra lanes (express_lanes)" in txt and "$" not in txt, txt
r0 = G.entry(gv, T, {"labels": [1], "types": {"new": 1}}, None, burn=None, express_lanes=4); assert r0["over_p0"] is None and "P0 rule" not in G.plain(r0)

# 3) version stamp: commit and load time, shown by the state line (governor.json text)
s = G.stamp(); assert re.search(r"governor [0-9a-f]{7,}|governor unknown", s) and "loaded" in s, s
assert s in R.governor_stamp_text() or R.governor_stamp_text().strip(" ·") == s.strip(" ·")

# 4) a cap without an expiry cannot raise the lanes above the formula; with an expiry it can; lowering is always allowed
g = {"lanes": 1, "stop": False, "n_hi": 8, "n_lo": 0, "week_reset": T + 99999, "why": "auto"}
g1, ex = R.override_apply(g, {"mode": "lanes", "n": 8, "until": None, "until_reset": False}, T); assert g1["lanes"] == 1 and "no expiry" in (g1.get("cap_note") or ""), g1
g2, ex = R.override_apply(g, {"mode": "lanes", "n": 8, "until": T + 3600, "until_reset": False}, T); assert g2["lanes"] == 8
g3, ex = R.override_apply({**g, "lanes": 5}, {"mode": "lanes", "n": 2, "until": None, "until_reset": False}, T); assert g3["lanes"] == 2
g4, ex = R.override_apply(g, {"mode": "lanes", "n": 8, "until": None, "until_reset": False, "until_merged": [5]}, T); assert g4["lanes"] == 8
# 5) #1136 polish (#2742): an owner cap of 3 beats an AI decision of 0 lanes (the override runs AFTER the governor decision, inside the core's bounds)
ai0 = {"lanes": 0, "stop": False, "n_hi": 8, "n_lo": 0, "week_reset": T + 99999, "why": "governor: 0 lanes"}
g5, ex = R.override_apply(ai0, {"mode": "lanes", "n": 3, "until": T + 3600, "until_reset": False}, T)
assert g5["lanes"] == 3 and "override" in g5["why"], g5
print("OK")
