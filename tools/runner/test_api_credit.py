"""#1352 monthly API credit: switch off, stop at 90%, fallback, key only in the subprocess env, unused alert. Run: python3 tools/runner/test_api_credit.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
os.environ["OREN_TEST"] = "1"
kf = os.path.join(tempfile.mkdtemp(), "key"); open(kf, "w").write("sk-test-123\n"); os.environ["OREN_API_KEY_FILE"] = kf
import json, subprocess, sys, time
sys.argv.append("--dry-run")
import runner as R
import api_credit as A

NOW = time.mktime((2026, 11, 20, 12, 0, 0, 0, 0, -1))
calls = []
def fake(cmd, **kw):
    calls.append((list(cmd), kw.get("env")))
    return subprocess.CompletedProcess(cmd, 0, json.dumps({"result": "ANS", "total_cost_usd": 1.5}), "")
def cfg(**k): R.CFG["api_credit"] = {"enabled": True, "jobs": ["ai_governor"], "monthly_usd": 10, "stop_pct": 90, "cycle_day": 1, "owner_confirmed_no_autoreload": False, **k}
def reset(): calls.clear(); A._save({})

# off by default: the shipped config
assert R.CFG["api_credit"]["enabled"] is False
# switch off -> plain call, no key, no log
R.CFG["api_credit"] = {"enabled": False, "jobs": ["ai_governor"], "monthly_usd": 10}; reset()
A.run("ai_governor", fake, ["claude", "-p"], NOW)
assert calls[0][1] is None and "--output-format" not in calls[0][0] and not A._load().get("calls")
# switch on, other job -> plain
cfg(); reset(); A.run("ai_observer", fake, ["claude", "-p"], NOW); assert calls[0][1] is None
# on but owner has not confirmed auto-reload off -> plain
cfg(); reset(); A.run("ai_governor", fake, ["claude", "-p"], NOW); assert calls[0][1] is None
# confirmed: key only in the subprocess env, never in os.environ; plain-text result returned; spend logged
cfg(owner_confirmed_no_autoreload=True); reset(); p = A.run("ai_governor", fake, ["claude", "-p"], NOW)
assert calls[0][1]["ANTHROPIC_API_KEY"] == "sk-test-123" and "ANTHROPIC_API_KEY" not in os.environ
assert p.stdout == "ANS" and abs(A.spent(NOW) - 1.5) < 1e-9 and "sk-test" not in json.dumps(A._load())
# no stop at 90%: 10 calls = 15 USD of a 10 USD amount still use the key
for _ in range(9): A.run("ai_governor", fake, ["claude", "-p"], NOW)
assert A.allowed("ai_governor", NOW) and calls[-1][1] and A.spent(NOW) == 15.0
# the API refuses (rc 1, or is_error): the same call runs again on the normal path
for bad in (subprocess.CompletedProcess([], 1, "", "credit balance too low"), subprocess.CompletedProcess([], 0, json.dumps({"is_error": True, "result": "x"}), "")):
    calls.clear()
    def f2(cmd, **kw):
        calls.append((list(cmd), kw.get("env")))
        return bad if kw.get("env") else subprocess.CompletedProcess(cmd, 0, "PLAIN", "")
    p = A.run("ai_governor", f2, ["claude", "-p"], NOW)
    assert p.stdout == "PLAIN" and len(calls) == 2 and calls[1][1] is None and "--output-format" not in calls[1][0], calls
# missing key -> fallback
cfg(owner_confirmed_no_autoreload=True); A.KEYFILE = A.Path(kf + "-none"); reset(); A.run("ai_governor", fake, ["claude"], NOW); assert calls[0][1] is None
# unused alert: once, only late in the cycle
cfg(owner_confirmed_no_autoreload=True); reset(); late = time.mktime((2026, 11, 26, 12, 0, 0, 0, 0, -1))
assert A.unused_alert(NOW) is None and "unused" in A.unused_alert(late) and A.unused_alert(late) is None
cfg(); reset(); A.run("ai_governor", fake, ["claude"], late); A._save({"calls": [{"at": late, "usd": 5}]}); assert A.unused_alert(late) is None
print("ok")
