"""#3739: with many lanes allowed the lane check read GitHub again for every pick in every round, and after the read budget ran out
even cleared issues were refused (no pass started). Each issue is checked once per pass / tick; cleared ones stay candidates.
Run: python3 tools/runner/test_3739_refuse_once.py"""
import os, sys, tempfile, time; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, runner as R; R.FACTORY_MAX = 100   # #3766: not about the factory cap

W.log = lambda m: None
GV = {"lanes": 20, "stop": False, "pace_far": False}
def mk(n, extra=()): return {"number": n, "labels": ["ready-for-agent", "pack", *extra], "title": f"t{n}", "body": "## Acceptance\n1. x", "createdAt": "2026-12-12T00:00:00Z", "updatedAt": "2026-12-12T00:00:00Z"}
def choose(n_issues, lanes, refuse):
    issues = [mk(n) for n in range(1, n_issues + 1)]
    return R.pass_choice(issues, 0, lanes, GV, 0, lambda n: False, refuse=refuse, off=lambda n: False)

# 1. pass_choice asks the refusal check at most once per issue, however many rounds it takes
seen = {}
def counting(n): seen[n] = seen.get(n, 0) + 1; return n % 3 == 0       # every third issue is refused -> several rounds
picks = choose(30, 20, counting)
assert seen and max(seen.values()) == 1, {n: c for n, c in seen.items() if c > 1}
assert picks and all(c["number"] % 3 for c, _ in picks), [c["number"] for c, _ in picks]

# 2. watchdog: each issue is read once per tick; a cleared issue stays cleared after the budget runs out; the rest are refused
now = [0.0]; reads = []
def slow(n): reads.append(n); now[0] += 2; return False
f = W.refuse_unreadable(slow, budget_s=10, clock=lambda: now[0])
first = [f(n) for n in range(1, 21)]
cleared = [n for n, r in zip(range(1, 21), first) if not r]
assert cleared and len(cleared) < 20, first
again = [f(n) for n in range(1, 21)]
assert again == first, (first, again)                                 # cleared stay cleared, others stay refused
assert len(reads) == len(cleared), (len(reads), len(cleared))        # no second read

# 3. slow reads, the ceiling of lanes: the cleared issues still start after the budget ran out
now = [0.0]; reads.clear()
f = W.refuse_unreadable(slow, budget_s=10, clock=lambda: now[0])
picks = choose(40, 20, f)
started = {c["number"] for c, _ in picks}
assert started and started <= set(reads), (started, reads)

# 4. slow reads, the ceiling of lanes and a long ready list: the choice ends inside the lock limit (reads ~ budget, not rounds x picks)
now = [0.0]; reads.clear()
f = W.refuse_unreadable(slow, budget_s=10, clock=lambda: now[0])
t0 = time.time(); picks = choose(200, 20, f)
assert time.time() - t0 < 20, "choice too slow"
assert now[0] <= 14 and len(reads) <= 7, (now[0], len(reads))        # fake read time stays about the budget
assert picks and {c["number"] for c, _ in picks} <= set(reads)
print("ok")
