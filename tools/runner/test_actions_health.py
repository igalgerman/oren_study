# #2856: alarm when GitHub Actions makes no check suite / startup_failure; the runner names that reason. python3 tools/runner/test_actions_health.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.argv.append("--dry-run")
import actions_health as A
import runner as R

T = 1_800_000_000.0
pr = lambda n, age, sha="s": {"number": n, "head": {"sha": sha}, "updated_at": None, "_push_at": T - age}
# 1) head with no actions suite: quiet before 15 min, an alarm after
assert A.missing_suites([pr(1, 600)], lambda sha: False, T) == []
assert A.missing_suites([pr(1, 901)], lambda sha: False, T) == [1]
assert A.missing_suites([pr(1, 901)], lambda sha: True, T) == []                      # has a suite: fine
# 2) startup_failure run
runs = [{"id": 1, "conclusion": "success"}, {"id": 2, "conclusion": "startup_failure"}]
assert A.startup_failures(runs) == [2]
assert A.startup_failures([]) == []
# 3) alarm text says nothing can merge; healthy -> no text
t = A.alarm_text([1, 2], [5])
assert "nothing can merge" in t and "#1" in t and "startup_failure" in t, t
assert A.alarm_text([], []) == ""
# 4) state file + runner reason for a waiting PR (verdict none)
A.write_state([7], [], T, R.RUNS)
why = A.wait_reason("none", T + 60, R.RUNS)
assert "GitHub Actions" in why and "#7" in why, why
assert A.wait_reason("pending", T + 60, R.RUNS) == ""                                 # only for "no checks"
A.write_state([], [], T, R.RUNS); assert A.wait_reason("none", T + 60, R.RUNS) == ""
assert A.wait_reason("none", T + 99999, R.RUNS) == ""                                 # stale state is not used
print("ok")
