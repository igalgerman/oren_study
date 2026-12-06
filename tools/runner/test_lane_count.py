# #2597: working lanes N vs allowed M: one state line, under-use / over-cap warning, clear, one log line a minute. python3 tools/runner/test_lane_count.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lane_count as L

T = 1_800_000_000.0; M = 60
iss = lambda n, *lb: {"number": n, "labels": list(lb)}

# working = in-progress issues (local and cloud alike), never `manual` ones
w = L.working([iss(5, "in-progress"), iss(3, "in-progress", "core"), iss(9, "manual", "in-progress"), iss(7, "ready-for-agent")])
assert w == [3, 5], w
# 1) the state line
assert L.state_line([3, 5], 4) == "lanes: working 2 (#3, #5), allowed 4", L.state_line([3, 5], 4)
assert L.state_line([], 0) == "lanes: working 0 (none), allowed 0"
# limiting factor names why
gate = {"lanes": 1, "ci_gate": {"reason": "6 PRs waiting for CI/merge"}, "rule": "x"}
assert "CI gate" in L.factor(gate, 3, True) and "6 PRs waiting" in L.factor(gate, 3, True)
assert L.factor({"lanes": 3, "rule": "r"}, 0, True) == "no ready work"
assert L.factor({"lanes": 3}, 2, False) == "poller down"
assert "day limit" in L.factor({"lanes": 3, "auto": {"room": 0}}, 2, True)
assert L.factor({"lanes": 3, "rule": "week budget"}, 2, True).startswith("governor")
# 2) under-use: N<M with ready work; warn only after 10 min; names the factor
st = {}
ev, st = L.check(st, 1, 3, 4, "CI gate: 6 PRs waiting", T); assert ev is None
ev, st = L.check(st, 1, 3, 4, "CI gate: 6 PRs waiting", T + 9 * M); assert ev is None
ev, st = L.check(st, 1, 3, 4, "CI gate: 6 PRs waiting", T + 10 * M)
assert ev and ev["kind"] == "under" and "CI gate" in ev["text"] and "working 1" in ev["text"] and "allowed 3" in ev["text"], ev
ev, st = L.check(st, 1, 3, 4, "CI gate: 6 PRs waiting", T + 11 * M); assert ev is None           # one raise per warning (the watchdog re-raises it by period)
# cleared when N == M, once
ev, st = L.check(st, 3, 3, 4, "x", T + 12 * M); assert ev and ev["kind"] == "clear" and "warn" not in st.get("kind", ""), ev
ev, st = L.check(st, 3, 3, 4, "x", T + 13 * M); assert ev is None
# under-use with no ready work is no warning
ev, st = L.check({}, 0, 3, 0, "no ready work", T); ev, st = L.check(st, 0, 3, 0, "no ready work", T + 30 * M); assert ev is None
# 3) over the cap: at once, and clears
ev, st = L.check({}, 5, 3, 2, "governor", T); assert ev and ev["kind"] == "over" and "working 5" in ev["text"], ev
ev, st = L.check(st, 3, 3, 2, "governor", T + M); assert ev and ev["kind"] == "clear"
# under-use warning also clears when N rises to M, and when the ready work is gone
ev, st = L.check({}, 1, 3, 4, "g", T); ev, st = L.check(st, 1, 3, 4, "g", T + 10 * M); assert ev["kind"] == "under"
ev, st = L.check(st, 1, 3, 0, "no ready work", T + 11 * M); assert ev and ev["kind"] == "clear"

# 4) the minute tick: one log line per minute with N, M, factor, ready; warn and clear each write one line; state in a file
logs, alarms = [], []
d = Path(tempfile.mkdtemp()); (d / "governor.json").write_text(json.dumps(gate | {"lanes": 3}), encoding="utf-8")
issues = [iss(1, "in-progress")] + [iss(10 + i, "ready-for-agent") for i in range(4)]
def tick(now, issues=issues): return L.tick(now, issues, d, logs.append, lambda r, s, t: alarms.append((r, t)))
tick(T); assert len(logs) == 1 and "working 1" in logs[0] and "allowed 3" in logs[0] and "ready 4" in logs[0] and "CI gate" in logs[0], logs   # the log names the CI gate
tick(T + 30); assert len(logs) == 1                                  # not twice in one minute
tick(T + 10 * M); assert any("WARN under-use" in l for l in logs) and alarms and alarms[-1][0] == "LANES-COUNT" and "CI gate" in alarms[-1][1], (logs, alarms)
n = len(alarms); tick(T + 11 * M); assert len(alarms) == n          # the standing task is raised once, not every minute
tick(T + 20 * M, issues + [iss(2, "in-progress"), iss(3, "in-progress")])    # N == M
assert any("CLEAR" in l for l in logs) and alarms[-1][1].startswith("CLEARED"), (logs, alarms)
# cloud issue counts like a local one: both are just in-progress issues; reading them failed (None) = poller down, no warning, logged
logs.clear(); tick(T + 40 * M, None); assert len(logs) == 1 and "poller down" in logs[0], logs
print("OK")
