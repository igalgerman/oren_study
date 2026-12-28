"""#3356: the inspector talks with the owner; alarms and reports go to the orchestrator (the inspector only through the alerts.py fallback).
1) a test per moved sender, 2) the REPORT prompt and usage_review target, 3) a scan that fails with file:line on any other direct send to the inspector."""
import os, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")   # tests never write to the live .runs
import re, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import runner as R

# ---- 1) senders: orchestrator only ----
sent = []
_hc = R.hc
R.hc = lambda *a, **k: (sent.append(a), (0, ""))[1]
try:
    import canary; canary._say("MISSED step")
    assert sent == [("send", "orchestrator", "MISSED step")], sent                       # canary.py
    sent.clear()
    import usage_review as UR; UR.R.USE_HERDR = True; UR.send_report("rep")
    assert sent == [("send", "orchestrator", "rep")], sent                               # usage_review.py report
finally: R.hc = _hc
assert not hasattr(R, "tell_all"), "runner.tell_all must be removed (#3356)"
assert "msg.py send orchestrator" in R.REPORT and "hc send" not in R.REPORT and "inspector message" not in R.PRIVACY0, "REPORT prompt text"
wd = (HERE / "watchdog.py").read_text(encoding="utf-8")
assert re.search(r'MI\.tick\(c, now, st, lambda t: alarm\("MISSION"', wd) and '_send_to("inspector"' not in wd, "mission lines go through alerts.py (orchestrator)"
# owner_q late alarm, control_health and handoff are covered in test_owner_q.py, test_control_health.py, test_handoff_auto.py

# ---- 3) the scan: every other direct send to the inspector fails with file and line ----
SEND = re.compile(r"""(send|tell\w*|_send_to|note|say)\(\s*["']inspector["']|"send",\s*"inspector"|["']by["']:\s*["']inspector["']|--as["'],\s*["']inspector["']|\.send\(["']inspector["']|\.ensure\(["']inspector["']|_raw_send\(["']inspector["']|\("inspector" if role""")
# file -> max number of allowed matching lines (None = any: the Slack and Dot routes until #3320 and #3321 change them)
ALLOWED = {
    "alerts.py": None,                 # checked by line text below
    "recover.py": 1,                   # REFRESH FAILED (not in #3356)
    "slack_bridge.py": None, "slack_io.py": None, "slack_accept.py": None, "slack_fakes.py": None, "tiers.py": None,   # the owner's Slack text and approvals
    "dot_approve.py": None, "dot_do.py": None, "dot_exec.py": None, "dot_factory.py": None, "dot_inbox.py": None,
    "roy_push.py": 1, "dot_latency.py": None, "dot_ops.py": None, "dot_protocol.py": None,                                           # Dot routes, #3321
}
ALERTS_OK = ('(inspector or (lambda t: R.hc("send", "inspector", stamped(t), timeout=30)[0]))(text)', '(inspector or (lambda t: R.hc("send", "inspector", stamped(t), timeout=30)[0]))(text + suffix)',
             'inspector = inspector or (lambda t: R.hc("send", "inspector", stamped(t), timeout=30)[0])',      # the fallback and INSPECTOR_ONLY routes: exactly these lines
             'rc, out = R.hc("send", "inspector", stamped(text), timeout=30)')      # #6371: send_inspector_alarm, the one line per PR at the approver cap
bad = []; seen = {}
for p in sorted(HERE.glob("*.py")):
    if p.name.startswith("test_") or p.name == Path(__file__).name: continue
    for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if line.lstrip().startswith("#") or not SEND.search(line): continue
        seen[p.name] = seen.get(p.name, 0) + 1
        if p.name == "alerts.py":
            if not any(ok in line for ok in ALERTS_OK): bad.append(f"{p.name}:{i}: {line.strip()[:120]}")
            continue
        if p.name not in ALLOWED or (ALLOWED[p.name] is not None and seen[p.name] > ALLOWED[p.name]): bad.append(f"{p.name}:{i}: {line.strip()[:120]}")
assert not bad, "direct send to the inspector, not in the allowed list (send to the orchestrator, or through alerts.py):\n" + "\n".join(bad)
print("test_inspector_routes ok")
