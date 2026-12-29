"""#1419 / #5661 phone_push: True only when the receiving session REPORTED that this alert's push was sent; a hand-off, a skipped push
(terminal active) and silence are not delivered; a skipped alert is not handed to that session again and again; sessions with no tool
are skipped; none left = log + alarm + False.
Run: python3 tools/runner/test_owner_push_1419.py"""
import json, os, re, subprocess, sys, tempfile, time
from pathlib import Path
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import owner_push as OP

sent, msgs, logs, alarms = [], [], [], []
def hc(*a, timeout=0): sent.append(a[1]); msgs.append(a[2]); return 0, ""
kw = dict(hc=hc, log=logs.append, alarm=alarms.append)
T = int(time.time())
def push(text, at=T): sent.clear(); msgs.clear(); return OP.phone_push(text, now=at, **kw)
def cli(*a): return subprocess.run([sys.executable, str(HERE / "owner_push.py"), *a], capture_output=True, text=True, env=os.environ)
def asked(flag): return re.search(rf"owner_push\.py {flag} (\w+) (\w+)`", msgs[0]).groups()

# a hand-off is not a delivery; the line names the session and the alert in each report command
assert push("late task #6183") is False and sent == ["inbox"], sent
name, aid = asked("--sent")
assert name == "inbox" and asked("--skipped") == ("inbox", aid) and "--no-tool inbox" in msgs[0] and "<" not in msgs[0], msgs[0]
assert not alarms and len(logs) == 1, logs
# no answer yet: not handed over again
assert push("late task #6183", T + 60) is False and sent == [], sent

# skipped (terminal active): not delivered, and this session does not get the same alert again; the other one gets one try
assert cli("--skipped", "inbox", aid).returncode == 0
assert push("late task #6183", T + 120) is False and sent == ["orchestrator"], sent
assert cli("--skipped", "orchestrator", aid).returncode == 0
for k in range(6):
    assert push("late task #6183", T + 180 + k) is False and sent == [], sent
assert not alarms, alarms
# the same alert with only its clock time and count changed is still the same one; another issue is a new one
assert OP.alert_id("late #7 x3 since 14:05, 30 min") == OP.alert_id("late #7 x4 since 14:09, 45 min")
assert OP.alert_id("late #7") != OP.alert_id("late #8") and OP.alert_id("lane 3 stuck") != OP.alert_id("lane 4 stuck")
# a day later it may be tried again
assert push("late task #6183", T + 2 * 86400) is False and sent == ["inbox"], sent

# reported sent: the next try is delivered, with no second push
assert push("disk stop") is False
_, aid = asked("--sent")
assert cli("--sent", "inbox", aid).returncode == 0
assert push("disk stop") is True and sent == [], sent
# ... and much later the same words are a new push
assert push("disk stop", T + 2 * 86400) is False and sent == ["inbox"], sent

# a hand-off that failed is not remembered: the next try hands it over
def down(*a, timeout=0): return 1, ""
assert OP.phone_push("net", hc=down, log=logs.append, alarm=alarms.append, now=T) is False
assert push("net") is False and sent == ["inbox"], sent

# inbox reports no tool: skipped; none left: failure, nothing handed over, one log + one alarm
assert cli("--no-tool", "inbox").returncode == 0
assert push("other") is False and sent == ["orchestrator"], sent
OP.mark_no_tool("orchestrator"); logs.clear(); alarms.clear()
assert push("third") is False and sent == [], sent
assert len(logs) == 1 and len(alarms) == 1 and "inbox" in alarms[0], (logs, alarms)
# atomic write leaves no temp file behind
assert not list(Path(os.environ["RUNNER_RUNS"]).glob("*.tmp"))
assert cli("--bogus").returncode == 2 and cli().returncode == 2 and cli("--sent", "inbox").returncode == 2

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
# #6312: ring() reaches the console as a notice that rings his phone; a plain notice does not
import console_mirror as CM
old_conf, old_http, posts = CM.conf, CM.http, []
CM.conf = lambda: {"url": "https://x.test/", "push_key": "k"}; CM.http = lambda m, url, key, body: posts.append((url, body)) or (200, {})
try:
    assert OP.console_notice("plain") and "ring" not in posts[-1][1], posts
    assert OP.ring("step") == 1
    assert posts[-1][0].endswith("/api/console/notice") and posts[-1][1]["ring"] is True and posts[-1][1]["text_he"] == "step", posts
finally: CM.conf, CM.http = old_conf, old_http
print("ok")
