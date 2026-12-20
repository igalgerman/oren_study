"""#1419 phone_push: True only when the receiver is KNOWN to have PushNotification; an unmarked receiver gets the line but the
result is False (callers use other channels); sessions that reported no tool are skipped; none left = log + alarm + False.
Run: python3 tools/runner/test_owner_push_1419.py"""
import json, os, subprocess, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import owner_push as OP

sent, msgs, logs, alarms = [], [], [], []
def hc(*a, timeout=0): sent.append(a[1]); msgs.append(a[2]); return 0, ""
kw = dict(hc=hc, log=logs.append, alarm=alarms.append)

# an unmarked receiver (maybe tool-less) must NOT count as pushed on the first try
assert OP.phone_push("x", **kw) is False and sent == ["inbox"], sent
assert len(alarms) == 0 and len(logs) == 1 and "not known" in logs[0], logs
# the line names the receiving session literally, so its --no-tool / --has-tool always matches the skip list
assert "--no-tool inbox" in msgs[0] and "--has-tool inbox" in msgs[0] and "<" not in msgs[0], msgs[0]
# send(): console down + unmarked receiver -> 0, so callers use the other channels
assert OP.send("x", console=lambda t: False, phone=lambda t: OP.phone_push(t, **kw)) == 0
# known to have the tool -> True
OP.mark_has_tool("inbox"); sent.clear(); msgs.clear()
assert OP.phone_push("x", **kw) is True and sent == ["inbox"], sent
# inbox reports no tool: skipped, orchestrator (unmarked) gets the line with ITS name, still False
OP.mark_no_tool("inbox"); sent.clear(); msgs.clear(); logs.clear()
assert "inbox" not in OP.has_tool_sessions()
assert OP.phone_push("x", **kw) is False and sent == ["orchestrator"], sent
assert "--no-tool orchestrator" in msgs[0] and "inbox" not in msgs[0].split("text:")[0], msgs[0]
OP.mark_has_tool("orchestrator"); sent.clear()
assert OP.phone_push("x", **kw) is True and sent == ["orchestrator"], sent
# none left: failure, nothing handed over, one log + one alarm
OP.mark_no_tool("orchestrator"); sent.clear(); logs.clear()
assert OP.phone_push("x", **kw) is False and sent == [], sent
assert len(logs) == 1 and len(alarms) == 1 and "inbox" in alarms[0], (logs, alarms)
# atomic write leaves no temp file behind
assert not list(Path(os.environ["RUNNER_RUNS"]).glob("*.tmp"))

# CLI: --no-tool / --has-tool write the files; anything else exits 2
cli = lambda *a: subprocess.run([sys.executable, str(HERE / "owner_push.py"), *a], capture_output=True, text=True, env=os.environ)
assert cli("--no-tool", "sessX").returncode == 0
assert "sessX" in json.loads((Path(os.environ["RUNNER_RUNS"]) / OP.NO_TOOL).read_text())
assert cli("--has-tool", "sessX").returncode == 0
assert "sessX" in OP.has_tool_sessions() and "sessX" not in OP.no_tool_sessions()
assert cli("--bogus").returncode == 2 and cli().returncode == 2

# the REAL alarm path (#1419 review): real alerts, temp RUNS, orchestrator unreachable, console off -> exactly one log line, no recursion
import alerts, runner as R
real_logs = []
old_log, old_console = R.log_line, OP.console_notice
R.log_line = real_logs.append
OP.console_notice = lambda t: False
try:
    assert OP.phone_push("y", hc=hc, log=real_logs.append) is False
    assert len(real_logs) == 1, real_logs
    assert "PHONE-PUSH" in alerts.NO_PUSH
finally:
    R.log_line, OP.console_notice = old_log, old_console
print("ok")
