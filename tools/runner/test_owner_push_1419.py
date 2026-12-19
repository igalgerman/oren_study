"""#1419 phone_push skips sessions that reported no PushNotification tool; no session left = log + alarm + False, and send() returns 0 so other channels run.
Run: python3 tools/runner/test_owner_push_1419.py"""
import os, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import owner_push as OP

sent, logs, alarms = [], [], []
def hc(*a, timeout=0): sent.append(a[1]); return 0, ""
kw = dict(hc=hc, log=logs.append, alarm=alarms.append)

assert OP.phone_push("x", **kw) is True and sent == ["inbox"], sent          # nothing marked: inbox takes it
OP.mark_no_tool("inbox"); sent.clear()
assert OP.phone_push("x", **kw) is True and sent == ["orchestrator"], sent   # inbox reported no tool: not chosen again
OP.mark_no_tool("orchestrator"); sent.clear()
assert OP.phone_push("x", **kw) is False and sent == [], sent                # none left: failure, nothing handed over
assert len(logs) == 1 and len(alarms) == 1 and "inbox" in alarms[0], (logs, alarms)
# send(): console down + phone fails -> 0 (callers then use the other channels)
assert OP.send("x", console=lambda t: False, phone=lambda t: OP.phone_push(t, **kw)) == 0
print("ok")
