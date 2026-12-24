"""#3632: a watchdog step that reads GitHub live stops its gh reads at its step budget (step_budget.json) instead of running into the abandon limit
(120/240 s). Each tick named in the issue, with every gh call taking 5 s, makes no more gh calls than its budget allows, and returns (no abandon).
Run: python3 tools/runner/test_watchdog_step_budget.py"""
import os, sys, tempfile, subprocess, math; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, runner as R

W.log = lambda *a: None; W.alarm = lambda *a, **k: None
now = [0.0]; spawned = []
R.ghcache._clock = lambda: now[0]
CALL_S = [5.0]
def fake_sub(argv, **k):
    spawned.append(argv); t = k.get("timeout")
    if t is not None and t < CALL_S[0]: now[0] += t; raise subprocess.TimeoutExpired(argv, t)   # the fake gh honours the timeout
    now[0] += CALL_S[0]
    return subprocess.CompletedProcess(argv, 0, "[]", "")
R.subprocess.run = fake_sub
R._test_gh_guarded = lambda c: False; R.real_gh_blocked = lambda c, e: ""
R.ghcache.call = lambda cmd, raw, **k: raw()

NAMED = ("sos_tick", "conflicts_tick", "review_gap_tick", "console_views_tick", "mergegap_tick", "todo_tick", "ci_gate_tick", "merge_ok_sweep_tick", "check_lanes", "issues_stuck_tick", "due_tick")   # #4971: due_tick
assert set(NAMED) == set(W.SOFT_BUDGET_STEPS), "the test list and SOFT_BUDGET_STEPS must be the same set"   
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

# a call cut by the soft budget is NOT a GitHub outage: OUTAGE stays 0, gh_down stays off, the next step still reads GitHub
CALL_S[0] = 8.0; spawned.clear(); now[0] = 0.0; R.OUTAGE["until"] = 0
def eight():
    for i in range(10): R.run(["gh", "api", f"repos/x/y/issues/{i}"])
W.step("conflicts_tick", eight)      # budget 60 s: calls 1-7 ok (56 s), call 8 gets 4 s and times out
assert R.OUTAGE["until"] == 0, "a soft-budget cut set the shared GitHub OUTAGE"
seen = []
def nxt(): seen.append(R.run(["gh", "api", "repos/x/y/issues/99"]))
W.step("health_tick", nxt)
assert seen and seen[0][0] == 0, f"the next step must still read GitHub: {seen}"
print("ok soft cut leaves OUTAGE at 0")
# a step WITHOUT a soft budget is never cut at 20 s: no quiet skip, the old timeout path stays
spawned.clear(); now[0] = 0.0; R.OUTAGE["until"] = 0
def other():
    for i in range(6): R.run(["gh", "api", f"repos/x/y/issues/{i}"])
W.step("some_other_tick", other)
assert len(spawned) == 6, f"a non-named step was cut: {len(spawned)} calls"
print("ok non-named step is not cut")
# a WRITE (gh pr merge) in a soft-budget step is not cut by the read budget: reads used up the 60 s, the merge still runs and returns 0
CALL_S[0] = 5.0; spawned.clear(); now[0] = 0.0; R.OUTAGE["until"] = 0
got = []
def reads_then_merge():
    for i in range(30): R.run(["gh", "api", f"repos/x/y/pulls/{i}"])               # the reads stop at the 60 s budget
    got.append(R.run(["gh", "pr", "merge", "7", "--squash", "--match-head-commit", "a" * 40]))
W.step("mergegap_tick", reads_then_merge)
merges = [a for a in spawned if list(a[1:3]) == ["pr", "merge"]]
assert merges and got and got[0][0] == 0, f"the merge write was cut by the read budget: {got} {len(spawned)} calls"
assert len(spawned) - len(merges) <= math.ceil(W.budget_of("mergegap_tick") / 5.0), f"reads not capped: {len(spawned)}"
print("ok a merge write is not cut by the soft read budget")
print("OK")
