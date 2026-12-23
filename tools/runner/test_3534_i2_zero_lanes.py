"""#3534 (+ #4045): health I2 (runner pass age while work is ready) is not red while the governor holds 0 lanes on purpose (budget zero, as the watchdog's
check_lanes already excuses it), and a pass started by the health fix (I2 -> start-pass) updates the pass record (.runs/pass_start.json). No other metric changes.
Run: python3 tools/runner/test_3534_i2_zero_lanes.py"""
import os, tempfile, json, sys, subprocess
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-3534-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import health as H, health_act as HA

T0, M = 1_800_000_000, 60
from datetime import datetime, timezone
def iso(t): return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def lab(*n): return [{"name": x} for x in n]
cache_ = {"deploys": {}, "open": [{"number": 9, "body": "## Acceptance\n- x", "labels": lab("ready-for-agent", "pack", "P2"), "createdAt": iso(T0 - 3600), "comments": []}],
          "closed": [], "prs": []}

def i2_of(gov, ps=None):
    d = Path(tempfile.mkdtemp(prefix="hi2-"))
    (d / "pass_start.json").write_text(json.dumps(ps or {"ts": T0 - 120 * M, "key": [9]}), encoding="utf-8")
    if gov is not None: (d / "governor.json").write_text(json.dumps(gov), encoding="utf-8")
    c = H.snapshot(T0, d, {}, cache=cache_, gh=lambda p: json.dumps({"workflow_runs": []}), http=lambda u: 200, allow=lambda r: (True, ""), git=lambda a: "", conf={})
    assert c["ready"] == [9], c.get("_errors")
    rows = {r["id"]: r for r in H.collect(c)[0]}
    return rows["I2"]["c"], {k: r["c"] for k, r in rows.items()}

BZ = {"at": T0 - 5 * M, "lanes": 0, "stop": False, "rule": "budget zero", "budget_zero": {"until": T0 + 20 * 3600, "text": "week budget"}}
UP = {"at": T0 - 5 * M, "lanes": 2, "stop": False, "rule": "pace"}
c_zero, all_zero = i2_of(BZ)
c_up, all_up = i2_of(UP)
assert c_zero == "g", ("budget zero held + old pass_start.json = green", c_zero)
assert c_up == "r", ("budget above zero + old pass_start.json = still red", c_up)
assert i2_of({**BZ, "budget_zero": {"until": T0 - 60}})[0] == "r", "a budget 0 whose end passed excuses nothing"
assert i2_of(None)[0] == "r", "no governor file = no excuse"
# no other health check changes: every other metric reads the same with and without the budget 0 file
assert {k: v for k, v in all_zero.items() if k != "I2"} == {k: v for k, v in all_up.items() if k != "I2"}, "only I2 reads the budget 0"
print("ok I2: budget zero green, budget above zero red")

# the health fix's pass start records itself in pass_start.json (it ran runner.py with no record: I2 stayed red after a 'successful' fix)
R2 = Path(tempfile.mkdtemp(prefix="hp-"))
(R2 / "pass_start.json").write_text(json.dumps({"ts": T0 - 120 * M, "key": [9], "live_at": T0 - 110 * M}), encoding="utf-8")
started = []
out = HA._start_pass(runs=R2, now=T0, popen=lambda *a, **k: started.append(a))
ps = json.loads((R2 / "pass_start.json").read_text(encoding="utf-8"))
assert out == "started" and len(started) == 1 and ps["ts"] == T0 and "live_at" not in ps and ps.get("by") == "health", (out, ps)
assert list(ps.get("key")) == [], "no ready key: the watchdog's same-issues backoff never holds its own next start"
assert i2_of(UP, ps)[0] == "g", "a pass the health fix started counts as a fresh pass for I2"
print("ok health fix records its pass start")
print("OK test_3534_i2_zero_lanes")
