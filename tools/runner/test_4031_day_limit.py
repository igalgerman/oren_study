"""#4031: a deliberate day limit is not a stall, and PC load is named only for a wanted LOCAL start. Run: python3 tools/runner/test_4031_day_limit.py
Seams: sos.day_limit_hold + budget_zero.quiet_counts (the watchdog's SOS counts), lane_count.factor (the lanes line), reason.pc_blocks + runner.refusal_code
(the refusal the SOS names), gap_check.explain / day_limit (the gap check reason), owner_task.orphan_tabs (finished owner-task tabs outside the registry)."""
import os, tempfile, json; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import sos as S, budget_zero as BZ, lane_count as L, reason as X, gap_check as G, owner_task as O

T0 = 1_800_000_000
DAY = {"lanes": 0, "auto": {"room": -0.4, "used": 12.0, "limit": 11.6}, "why": "auto: day limit used", "rule": "auto"}

# --- 1. day limit used + 0 lanes: no SOS, the lanes line names the day limit
assert S.day_limit_hold(DAY) == "day limit used"
assert S.day_limit_hold({"lanes": 2, "auto": {"room": -1}}) is None, "lanes still allowed: the limit holds nothing"
assert S.day_limit_hold({"lanes": 0, "auto": {"room": 3.0}}) is None, "0 lanes for another reason: not the day limit"
assert S.day_limit_hold({}) is None and S.day_limit_hold(None) is None
c = BZ.quiet_counts({"raw": 4, "ready": 0, "refusal": "pc-load"}, bool(S.day_limit_hold(DAY)))
class IO:
    def __init__(self, c): self.lanes, self.ready, self.raw, self.refusal, self.starts, self.poller, self.code, self.sent, self.logs = 0, c["ready"], c["raw"], c["refusal"], [], None, 0, [], []
    def send(self, t): self.sent.append(t); return 0
    def log(self, t): self.logs.append(t)
    def kill(self, pid): pass
    def restart(self, pid): pass
f = Path(tempfile.mkdtemp()) / "sos.json"
io = IO(c)
for k in range(0, 120, 2): S.tick(T0 + k * 60, io, f)
assert io.sent == [], io.sent                                      # 2 h held by the day limit: no SOS at all
io2 = IO({"raw": 4, "ready": 0, "refusal": ""})                    # the same backlog without the day limit: SOS after 30 min (the rule itself still works)
f2 = Path(tempfile.mkdtemp()) / "sos.json"
for k in range(0, 40, 2): S.tick(T0 + k * 60, io2, f2)
assert io2.sent and "SOS" in io2.sent[0], io2.sent
assert L.factor(DAY, 4, True, working=0) == "day limit used", L.factor(DAY, 4, True, working=0)

# --- 2. pc-load only when the waiting start is local
assert X.pc_blocks(True, 1, 0, allowed=0) is False, "the governor allows 0 lanes (day limit): no local start is wanted, PC load holds nothing"
assert X.pc_blocks(True, 1, 0, allowed=2) is True, "a lane allowed, cloud paused, a local lane exists: PC load holds the start"
assert X.pc_blocks(True, 1, 2, allowed=2) is False, "a cloud lane can take it: not the PC"
assert X.pc_blocks(True, 1, 0) is True, "old callers (no allowed given) keep #3136"
import runner as R
R.pcload.busy = lambda *a, **k: True
R.diskwatch.stop_lanes_now = lambda *a, **k: False
R.LOCAL_LANES = 1
R.governor_now = lambda now=None: {"lanes": 0, "stop": False}
assert "pc-load" not in R.refusal_code(T0), R.refusal_code(T0)                    # day limit: 0 lanes, the start is not local
R.governor_now = lambda now=None: {"lanes": 2, "stop": False}
assert "pc-load" not in R.refusal_code(T0), R.refusal_code(T0)                    # cloud lanes free: the start goes to the cloud
R.refusal_state = lambda: {"at": T0 - 60, "error": "refused", "issue": 1}
rc = R.refusal_code(T0)
assert "pc-load" in rc and "cloud-pause" in rc, rc                                # cloud paused, a lane allowed: the waiting start is local

# --- 3. the gap check names the day limit, not UNKNOWN
assert "DAY-LIMIT" in G.GOOD
ex = G.explain({"wanted": 1, "startable": 2, "running": 0, "tasks": {5: {}, 6: {"blocked_by": True}}, "global": {"day_limit": True}})
assert ex["per_task"] == {5: "DAY-LIMIT", 6: "BLOCKED-BY"} and not ex["bad"], ex
assert G.day_limit({"lanes": 1, "auto": {"room": -0.2}}, 1) is True, "the floor lane runs, the day room is used: the limit holds the rest"
assert G.day_limit({"lanes": 0, "auto": {"room": 0}}, 0) is True, "0 lanes by the day limit"
assert G.day_limit({"lanes": 1, "auto": {"room": -0.2}}, 0) is False, "the floor lane is free: the floor still starts work, not the limit"
assert G.day_limit({"lanes": 3, "auto": {"room": 2.0}}, 0) is False and G.day_limit({}, 0) is False

# --- 4. a finished owner-task tab outside the owner worker registry is reported once by name
ws = [{"issue": 7001, "where": "local", "state": "running"}]
terms = {"owner-task-7001": {"status": "idle", "idle_s": 9000}, "owner-task-7002": {"status": "done", "idle_s": 4000},
         "owner-task-7003": {"status": "working", "idle_s": 0}, "owner-task-7004": {"status": "idle", "idle_s": 60}, "run-12": {"status": "idle", "idle_s": 9000}}
texts, seen = O.orphan_tabs(ws, terms, [])
assert len(texts) == 1 and "owner-task-7002" in texts[0] and "#7002" in texts[0] and seen == ["owner-task-7002"], (texts, seen)
texts2, seen2 = O.orphan_tabs(ws, terms, seen)
assert texts2 == [] and seen2 == ["owner-task-7002"], "reported once"
texts3, seen3 = O.orphan_tabs(ws, {k: v for k, v in terms.items() if k != "owner-task-7002"}, seen2)
assert texts3 == [] and seen3 == [], "the tab is gone: forgotten (a new tab of that issue is reported again)"
assert O.orphan_tabs(ws, None, ["owner-task-7002"]) == ([], ["owner-task-7002"]), "herdr unknown: nothing claimed, memory kept"
print("ok 4031")
