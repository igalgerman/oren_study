"""#3632: a watchdog step that reads GitHub live stops its gh reads at its step budget (step_budget.json) instead of running into the abandon limit
(120/240 s). Each tick named in the issue, with every gh call taking 5 s, makes no more gh calls than its budget allows, and returns (no abandon).
Run: python3 tools/runner/test_watchdog_step_budget.py"""
import os, sys, tempfile, subprocess, math; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, runner as R

W.log = lambda *a: None; W.alarm = lambda *a, **k: None
now = [0.0]; spawned = []
R.ghcache._clock = lambda: now[0]
def fake_sub(argv, **k):
    spawned.append(argv); now[0] += 5.0
    return subprocess.CompletedProcess(argv, 0, "[]", "")
R.subprocess.run = fake_sub
R._test_gh_guarded = lambda c: False; R.real_gh_blocked = lambda c, e: ""
R.ghcache.call = lambda cmd, raw, **k: raw()

NAMED = ("sos_tick", "conflicts_tick", "review_gap_tick", "console_views_tick", "mergegap_tick", "todo_tick", "ci_gate_tick", "merge_ok_sweep_tick")
for name in NAMED:
    budget = W.budget_of(name)
    assert name in W.SOFT_BUDGET_STEPS, f"{name} has no soft read budget"
    spawned.clear(); now[0] = 0.0
    def many():
        for i in range(200): R.run(["gh", "api", f"repos/x/y/issues/{i}"])   # a tick that reads item by item
    W.step(name, many)
    cap = math.ceil(budget / 5.0)
    assert 1 <= len(spawned) <= cap, f"{name}: {len(spawned)} gh calls in a {budget} s budget (cap {cap})"
    print(f"ok {name}: {len(spawned)} gh calls <= {cap} (budget {budget} s)")
print("OK")
