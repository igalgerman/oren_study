"""#5096: a ready canary in its own slot (#910) is started before the pass checks any other task, so a slow pass (or one ended at the pass.lock limit) never makes its
'start' step late. Seam: runner.run_pass; GitHub, the governor and the start itself are fakes that write down the order.
Run: python3 tools/runner/test_5096_canary_first.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json
import runner as R, starts
starts.ON_LIMIT = None

CANARY = 653
def it(n, *labels): return {"number": n, "labels": list(labels), "title": f"t{n}", "body": "## Acceptance\n- [ ] `x` ends with y\n", "createdAt": f"2026-12-01T00:00:{n % 60:02d}Z",
                            "updatedAt": "2099-12-21T00:00:00Z", "author": {"login": "igalgerman"}}
def canary(*more): return it(CANARY, "canary", "express", "P3", "pack", *more)
TASKS = [it(n, "ready-for-agent", "pack", "P1") for n in (701, 702, 703)]
PARKED = [it(n, "blocked", "pack", "P2") for n in (801, 802)]
GV = {"lanes": 2, "stop": False, "why": "ok", "pct": 10}

R.DRY, R.USE_HERDR, R.TERM, R.CANARY_SLOT, R.FACTORY_MAX = False, True, "t", 1, 100
R.stats.read_events = lambda *a, **k: []
for name in ("ensure_labels", "write_queue", "ask_acceptance", "core_limit_pass", "notify_pass", "tell_orchestrator", "set_labels"): setattr(R, name, lambda *a, **k: None)
R.migrate_human = R.dedupe_open_prs = lambda: []
R.spawn_lanes = lambda: (0, "")
R.drop_over = lambda chosen, state=None: chosen
R.held_refuse = lambda *a, **k: (lambda n: False)
R.pr_waits = lambda n, *a, **k: False
R.fresh_probe = lambda n, now=None: ""

def one_pass(issues, gv=GV, ended_at=None, slot=1, fail=False):
    """Run one pass -> the order of ('check' | 'resume' | 'start', issue). ended_at = the process is killed while it checks that issue."""
    order = []
    def check(n):
        order.append(("check", n))
        if n == ended_at: raise KeyboardInterrupt
        return False
    def start(chosen, wmap, **k):
        if fail and [c["number"] for c in chosen] == [CANARY]: raise OSError("no window")
        order.extend(("start", c["number"]) for c in chosen); return [(c["number"], "started") for c in chosen]
    R.CANARY_SLOT, R.governor_pass, R.refuse_logged, R.start_chosen = slot, (lambda *a, **k: dict(gv)), check, start
    R.resume_lookup = lambda n: order.append(("resume", n))
    R.gh = lambda *a, **k: (0, json.dumps([{**i, "labels": [{"name": l} for l in i["labels"]]} for i in issues])) if a[:2] == ("issue", "list") else (0, "{}")
    try: assert R.run_pass() == 0
    except KeyboardInterrupt: pass
    return order
begun = lambda order: [n for k, n in order if k == "start"]

# 1. the canary starts before the first read about any other task, and the others still start after it
o = one_pass([canary("ready-for-agent"), *TASKS, *PARKED])
assert begun(o)[0] == CANARY, o
assert {n for _, n in o[:o.index(("start", CANARY))]} == {CANARY}, f"other tasks were read before the canary started: {o}"
assert begun(o).count(CANARY) == 1 and set(begun(o)) & {701, 702, 703}, o
assert "started=3" in (R.RUNS / "runner.log").read_text(encoding="utf-8").splitlines()[-1], "the canary counts in the pass line, next to 2 normal lanes"
# 2. a pass ended half way (pass.lock limit) has started the canary
o = one_pass([canary("ready-for-agent"), *TASKS], ended_at=701)
assert begun(o) == [CANARY], o
# 3. the old holds stay: governor stop, a canary that runs already, no slot of its own (then it is an ordinary pick)
assert CANARY not in begun(one_pass([canary("ready-for-agent"), *TASKS], gv={**GV, "stop": True}))
assert CANARY not in begun(one_pass([canary("ready-for-agent", "in-progress"), *TASKS]))
assert begun(one_pass([canary("ready-for-agent"), *TASKS], ended_at=701, slot=0)) == [CANARY]      # an express pick goes first and starts after its own check (#5527)
# 4. an early start that fails never stops the pass: the other tasks start
o = one_pass([canary("ready-for-agent"), *TASKS], fail=True)
assert set(begun(o)) & {701, 702, 703}, o
print("ok #5096 canary first")
