# #2358: the governor reads CI health + merge backlog; a manual cap expires by itself. python3 tools/runner/test_ci_gate.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.argv.append("--dry-run")
import ci_gate as C
import runner as R

T = 1_800_000_000.0
g = lambda **k: {"lanes": 8, "ready": 20, "stop": False, "why": "core", **k}
S = lambda w=0, c=0, m=2.0, f=2.0: C.signals(w, c, m, f)

# backlog up -> one lane fewer per step (5 min), never below the floor; clear -> one up, step by step
a, why, st = C.decide({}, S(w=9), 8, 1, T); assert a == 7 and "9 PRs" in why, (a, why)
a, _, st = C.decide(st, S(w=9), 8, 1, T + 60); assert a == 7                                # too soon: held
a, _, st = C.decide(st, S(w=9), 8, 1, T + 300); assert a == 6
a, _, st = C.decide(st, S(c=3), 8, 1, T + 600); assert a == 5 and "main runs queued" in _         # main runs queued
a, _, st = C.decide(st, S(w=0), 8, 1, T + 900); assert a == 6                               # clear: +1 only
a, _, st = C.decide(st, S(w=0), 8, 1, T + 1200); assert a == 7
a, _, st = C.decide(st, S(w=0), 8, 1, T + 1500); assert a == 8
a, _, st = C.decide(st, S(w=0), 8, 1, T + 1800); assert a == 8                              # never above the cap given
assert C.decide({"allowed": 1, "at": T - 999}, S(w=9), 8, 1, T)[0] == 1                      # floor
assert C.pressure(S(w=4, m=1, f=5))[0] == "up"                                               # finishes outrun merges
assert C.pressure(S(w=4))[0] == "hold"
# reaction: a change in the signals shows in the lanes within 10 min (two steps of 5 min)
# #2606: the gate never cuts lanes; busy/red CI is only a warning (reason named, lanes = the formula number)
gv, st = C.apply(g(), {"allowed": 8, "at": T - 400}, S(w=9), T); assert gv["lanes"] == 8 and gv["ci_gate"]["allowed"] == 8 and gv["ci_gate"]["warning"] and "9 PRs" in gv["ci_gate"]["reason"] and "CI gate" not in gv["why"], gv
gv, _ = C.apply(g(), {}, S(w=7, c=2), T); assert gv["lanes"] == 8 and gv["ci_gate"]["warning"] and "queued" in gv["ci_gate"]["reason"], gv   # waiting >= 6 and queued >= 2
gv, _ = C.apply(g(), {}, S(w=0), T); assert gv["lanes"] == 8 and not gv["ci_gate"]["warning"]
assert C.apply(g(stop=True), {}, S(w=9), T)[0]["lanes"] == 8                                 # a stop is not touched
gv, _ = C.apply(g(), {}, None, T); assert gv["lanes"] == 8                                   # no signals: unchanged

# manual cap: condition-based expiry, says so
ov = R.override_make("8", T, until_merged=[2328, 2329]); assert ov["until"] is None and ov["until_merged"] == [2328, 2329] and ov["mode"] == "lanes" and ov["n"] == 8
assert not C.merged_done(ov, lambda n: "CLOSED" if n == 2328 else "OPEN")
assert C.merged_done(ov, lambda n: "CLOSED") and not C.merged_done({"mode": "lanes"}, lambda n: "CLOSED")
assert "#2328, #2329" in C.cap_text(ov, T) and "merged" in C.expired_text(ov)
R.override_make("8", T)["set"]
# runner.override_step: the cap holds while open, is gone once signals say both are closed (governor line says so)
runs = R.RUNS; (runs / "override.json").write_text(json.dumps(ov))
(runs / "ci_signals.json").write_text(json.dumps({"closed": {"2328": True, "2329": False}, "at": T}))
gv = R.override_step({**g(), "n_hi": 12, "n_lo": 1, "week_reset": T + 9999}, T)
assert gv["lanes"] == 8 and "2328" in gv.get("cap_note", ""), gv
(runs / "ci_signals.json").write_text(json.dumps({"closed": {"2328": True, "2329": True}, "at": T}))
gv = R.override_step({**g(lanes=3), "n_hi": 12, "n_lo": 1, "week_reset": T + 9999}, T)
assert gv["lanes"] == 3 and "override" not in gv                                             # cap no longer applied
# alarms: cap older than 6 h; lanes far below allowed while ready work exists (for 15 min)
_old = {"mode": "lanes", "n": 2, "set": T - 7 * 3600, "until": T + 3600}
assert [r for r, _ in C.alarms(_old, 1, 1, 0, None, T)] == ["lane-cap-old"]
assert [r for r, _ in C.alarms({"mode": "lanes", "n": 2, "set": T - 7 * 3600, "until": None, "until_merged": [5]}, 1, 1, 0, None, T)] == ["lane-cap-old"]   # #3003: ends on merge = still in force
assert not C.alarms({**_old, "mode": "normal"}, 1, 1, 0, None, T)                          # #3003: normal = no cap
assert not C.alarms({**_old, "until": T - 60}, 1, 1, 0, None, T)                           # #3003: end time passed, file still there
assert not C.alarms(_old, 1, 1, 0, None, T, obeyed=False)                                  # #3003: governor ignores it
assert not C.alarms({"set": T - 3600}, 1, 1, 0, None, T)
assert [r for r, _ in C.alarms(None, 2, 8, 5, T - 1000, T)] == ["lanes-below-allowed"]
assert not C.alarms(None, 2, 8, 5, T - 100, T) and not C.alarms(None, 2, 8, 0, T - 1000, T)
assert "2 running, 8 allowed" in C.hourly_line(2, 8, "why")
# reading the signals from synthetic GitHub answers
def get(path):
    if path.startswith("pulls"): return [{}] * 7
    if path.startswith("actions"): return {"workflow_runs": [{"conclusion": "cancelled"}, {"status": "queued"}, {"conclusion": "success"}]}
    return {"state": "closed"} if path.endswith("2328") else {"state": "open"}
ev = [{"ts": T - 60, "event": "merged"}] * 3 + [{"ts": T - 60, "event": "worker_done"}] * 6
s = C.read(T, get, ev, [2328, 2329]); assert s["waiting"] == 7 and s["cancelled"] == 1 and s["closed"] == {"2328": True, "2329": False} and s["merges_h"] == 1.0 and s["finishes_h"] == 2.0, s   # #5915: the cancelled (superseded) run does not count, the queued one does
print("ok")
