"""#2412 v1: automatic week-only lanes with a soft daily limit (16-18 % of the week). Run: python3 tools/runner/test_auto_lanes.py
Synthetic weeks: even days stay inside the band, a burst day is slowed (never stopped), an under day catches up inside the band, the override of 8 is ignored."""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-auto-lanes-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys, json; sys.argv.append("--dry-run")
import auto_lanes as A
import runner as r

H, D = 3600, 86400
RESET = 1_800_000_000
START = RESET - 7 * D
def S(at, week, busy=0): return {"at": at, "week": week, "busy": busy, "stages": 0}
def core(week, now, **kw): return {"lanes": 3, "stop": False, "n_lo": 1, "n_hi": 12, "week_pct": week, "week_reset": RESET, "why": "w", **kw}
G = {"step": 2, "ceiling": 12, "target": 99}

# soft limit: always inside the band; behind -> the top of it, ahead -> the bottom
assert A.soft_limit(0, RESET, START) == 16.0                      # 99/7 = 14.1 -> floor of the band
assert A.soft_limit(95, RESET, START + 6 * D) == 4.0              # the last day: only what is left to the target
assert abs(A.soft_limit(50, RESET, START + 4 * D) - 16.33) < 0.01  # 49 left over 3 days
assert A.soft_limit(10, RESET, START + 4 * D) == 18.0             # far behind: capped at 18, never more
assert A.soft_limit(90, RESET, START + 4 * D) == 9.0 and A.soft_limit(70, RESET, START + 4 * D) == 16.0
# status
now = START + 2 * D + 6 * H; hist = [S(START + 2 * D - 60, 30.0), S(now - H, 33.0)]
st = A.status(34.0, RESET, hist, now); assert st["w0"] == 30.0 and abs(st["used"] - 4.0) < 1e-9 and st["limit"] >= 16 and st["room"] > 0, st
assert A.status(None, RESET, hist, now) is None and A.status(34.0, now - 1, hist, now) is None
# a burst day: used above the limit -> the floor, not 0, not a stop
g = A.apply(core(30 + 19, now), 3, [S(START + 2 * D - 60, 30.0)], now, G, prev=6)
assert g["lanes"] == 1 and g["rule"] == "auto lanes" and not g["stop"] and g["auto"]["room"] < 0, g
# room left: lanes by room / hours / cost, at most `step` from the previous count
g = A.apply(core(31, now), 3, [S(START + 2 * D - 60, 30.0)], now, G, prev=2)
assert 1 <= g["lanes"] <= 4 and "soft limit" in g["why"], g
# a stop is never lifted, no reading = the core's count
_s = A.apply(core(31, now, stop=True), 0, hist, now, G); assert _s["stop"] and _s["lanes"] == 0, _s
assert A.apply({**core(31, now), "week_pct": None}, 3, hist, now, G)["lanes"] == 3
# the day boundary: the first day of the week has day start = week start
st0 = A.status(2.0, RESET, [], START + 5 * H, 99); assert st0["w0"] == 2.0

# one simulated week, hourly, true cost 0.25 %/h per busy lane, control 0.1 %/h; work always ready
def week(burst_day=None, burst=0.0, hours=168):
    w, hist, prev, days = 0.0, [], 3, [0.0] * 7
    for k in range(hours):
        t = START + k * H
        hist.append(S(t, round(w, 1), prev))
        g = A.apply(core(round(w, 1), t), 3, hist[-72:], t, G, prev=prev)
        n = g["lanes"]; prev = n
        add = 0.1 + 0.25 * n + (burst if burst_day == k // 24 and k % 24 == 2 else 0.0)
        w += add; days[k // 24] += add
    return w, days
w, days = week()
assert all(d <= 18.6 for d in days[:6]), days                                  # even days stay inside the band (one pass of slack)
assert min(days[:6]) >= 10.0 and days[6] < days[5] and w < 105, (w, days)    # the last day only gets what is left (the floor lane keeps burning; the week stop #698 is separate)
wb, db = week(burst_day=2, burst=15.0)
assert db[2] < 15.0 + 18.0 + 4 and max(db[3:6]) <= 18.6, db                    # the burst day is slowed (lanes at the floor), later days stay inside the band
assert db[2] - 15.0 <= 18.6, db
# runner: the override of 8 is ignored, the governor line shows today's soft limit and use
for f in ("usage.json", "usage_hist.jsonl", "governor.json"): (r.RUNS / f).unlink(missing_ok=True)
import time
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
(r.RUNS / "usage.json").write_text(json.dumps({"five_h_pct": None, "week_pct": 31.0, "at": iso(now - 30), "week_reset": iso(RESET)}))
(r.RUNS / "usage_hist.jsonl").write_text("".join(json.dumps(x) + "\n" for x in hist), encoding="utf-8")
(r.RUNS / "override.json").write_text(json.dumps(r.override_make("8", now)))
gv = r.governor_pass(2, now=now, ready=20, models={"sonnet": 2})
assert gv["rule"] == "auto lanes" and gv["lanes"] < 8 and "override" not in gv, gv
assert "soft limit" in r.governor_text(gv) and "auto lanes" in r.decision_line(gv, 2), (r.governor_text(gv), r.decision_line(gv, 2))
print("ok #2412 auto lanes: band, burst day slowed, catch-up, override ignored")
