"""#4788: effort trial 48 h check + factory_max_pct = 100 means no hold and no alarm. Run: python3 tools/runner/test_effort_trial.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import effort_trial as E, localcfg, runner as R, ready_hold as RH, usage_alarms as U
from pathlib import Path

cfg = localcfg.load(Path(E.__file__).resolve().parent)
assert cfg["factory_max_pct"] == 100, "owner 19 Dec: no factory cap"
assert not E.medium_now(cfg["control_models"]), "#5205: trial reverted, orchestrator and inbox on the default effort"
assert R.factory_over({"game": 0, "infra": 50}, 100) is False, "100 = never over"
R.FACTORY_MAX = 100
iss = [{"number": 1, "labels": ["ready-for-agent", "infra"], "body": "", "createdAt": "2026-12-07T00:00:00Z"}]
assert RH.split(iss, [], max_core=1)["startable"] == [1] and "factory" not in RH.split(iss, [], max_core=1), "100: no factory hold"
out, _ = U.evaluate({}, 0, [], 1_000_000.0 + 3600, {}, live=(1, 0, 4, {}))
assert not [x for x in out if x[0] == "FACTORY-CAP"], "100: no FACTORY-CAP alarm"

H, N = 3600.0, 10_000_000.0
old = [N - i * H for i in range(0, 48)]                 # 1 merge per hour before
st, m = E.step(N, {}, True, old, {"a": 10}, {"a": 5}); assert m is None and st["start"] == N and st["before"] == 1.0
st, m = E.step(N + 47 * H, st, True, old, {"a": 10}, {"a": 5}); assert m is None, "before 48 h: quiet"
new = [N + i * H for i in range(1, 49)]
st2, m = E.step(N + 48 * H, st, True, old + new, {"a": 30}, {"a": 15}); assert m and "KEEP" in m and "EFFORT-TRIAL" in m, m
assert E.step(N + 60 * H, st2, True, old + new, {"a": 30}, {"a": 15})[1] is None, "fires once"
slow = [N + i * 4 * H for i in range(1, 13)]
_, m = E.step(N + 48 * H, st, True, old + slow, {"a": 30}, {"a": 15}); assert m and "REVERT" in m and "merges per hour" in m, m
_, m = E.step(N + 48 * H, st, True, old + new, {"a": 30}, {"a": 11}); assert m and "REVERT" in m and "acted" in m, m
assert E.step(N, {}, False, old, {}, {})[1] is None
print("ok effort trial")
