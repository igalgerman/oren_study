# #4290: lane-count lines that need no action (CHANGED / CLEARED) are digested; an over-cap warning still wakes at once;
# quality guard: a real action message is delivered by the spam gate, an idle nudge is dropped.
# python tools/runner/test_lane_wake_4290.py
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys; sys.argv.append("--dry-run")
import alerts as A
import spam_gate as SG
assert A.instant("LANES-COUNT", "WARN over the cap: working 4, allowed 3")
assert not A.instant("LANES-COUNT", "CHANGED working 1 of 3; limiting factor week brake")
assert not A.instant("LANES-COUNT", "CLEARED lanes count: ok")
runs = os.environ["RUNNER_RUNS"]
ok, why = SG.check("orchestrator", "[watchdog>orchestrator ALARM a1] PR 5 is red, fix it", runs); assert ok, why
ok, why = SG.check("orchestrator", "FYI: PR 7 reviewed, no action needed", runs); assert not ok, why
print("ok #4290 lane-count info goes to the digest; only a real action message wakes")
