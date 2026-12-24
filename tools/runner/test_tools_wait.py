"""#5019: the tests gate waits for the live named test checks, never for the shared cache's one nameless rollup state.
The cache keeps ONE nameless state per PR (ghcache._flat) and a pending one stays cached (ghcache._collapsed_red), so precheck.tests_pending
found no `tools` check in it, the wait said "green" at once and the live pre-check read then raised Blocked ('a test check is still running').
Run: python3 tools/runner/test_tools_wait.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import sys
sys.argv.append("--dry-run")
import runner as R, prfake

def f(path, a=1, d=0): return {"path": path, "additions": a, "deletions": d}
BASE = {"state": "OPEN", "isDraft": False, "labels": [{"name": "pack"}], "body": "Summary\nFixes #7", "mergeable": "MERGEABLE",
        "files": [f("tools/runner/x.py", 40, 2), f("tools/runner/test_x.py", 9)]}
RUNNING = {**BASE, "statusCheckRollup": [{"name": "tools", "workflowName": "tests", "status": "IN_PROGRESS", "conclusion": ""}]}
GREEN = {**BASE, "statusCheckRollup": [{"name": "tools", "workflowName": "tests", "status": "COMPLETED", "conclusion": "SUCCESS"}]}
CACHED = {**BASE, "statusCheckRollup": [{"state": "PENDING", "conclusion": "PENDING"}]}     # the cache's one nameless state (ghcache._flat)

def views(calls): return sum(1 for a in calls if a and a[0] == "api" and a[1].split("?")[0].count("/") == 4 and "/pulls/" in a[1])

def live(seq, calls):
    """A fake gh whose PR moves to the next state of `seq` at each new PR read (the last state stays); the cached `pr view` is CACHED."""
    st = {"i": -1}
    def now():
        if views(calls) - 1 > st["i"]: st["i"] = min(views(calls) - 1, len(seq) - 1)
        return seq[st["i"]]
    return prfake.gh(now, stale=CACHED, calls=calls)

orig = (R.gh, R.ghcache.budget.level, R.flaky_rerun)
try:
    R.flaky_rerun = lambda *a, **k: {}
    R.ghcache.budget.level = lambda: "normal"
    # 1. the cache holds a nameless PENDING while the live `tools` check runs -> the gate waits, the review starts once it is green, no Blocked
    seq = [RUNNING, RUNNING, GREEN]; calls = []; sl = []
    R.gh = live(seq, calls)
    assert R.tests_gate(7, 5, sleep=sl.append, max_wait_s=600) is None, "green after the wait: the review starts"
    assert len(sl) == 2, f"the gate waited while the live check ran: {sl}"
    assert not any(a[:2] == ("pr", "view") and "statusCheckRollup" in " ".join(a) for a in calls), "the wait never reads the cached `pr view` rollup"

    # 2. still pending after the full wait -> Blocked as today, no review starts
    calls = []; sl = []; R.gh = prfake.gh(RUNNING, stale=CACHED, calls=calls)
    try: R.tests_gate(7, 5, sleep=sl.append, max_wait_s=300); raise AssertionError("a pending check must block")
    except R.Blocked as e: assert "still pending" in str(e) and "#3676" in str(e), e
    assert len(sl) == 5, sl

    # 3. low budget: no review starts on a pending check, and the reads stay bounded (a slower poll, not 20 reads)
    for lv in ("slow", "critical"):
        R.ghcache.budget.level = lambda lv=lv: lv
        calls = []; sl = []; R.gh = prfake.gh(RUNNING, stale=CACHED, calls=calls)
        try: R.tests_gate(7, 5, sleep=sl.append, max_wait_s=1200); raise AssertionError(f"{lv}: a pending check must block")
        except R.Blocked as e: assert "#3676" in str(e), e
        assert views(calls) <= 6, f"{lv}: {views(calls)} PR reads under a low budget"
        # and once the check goes green under a low budget the review starts
        seq = [RUNNING, GREEN]; calls = []; sl = []
        R.gh = live(seq, calls)
        assert R.tests_gate(7, 5, sleep=sl.append, max_wait_s=1200) is None, lv
        assert len(sl) == 1 and sl[0] > 60, f"{lv}: one slower step {sl}"
finally:
    R.gh, R.ghcache.budget.level, R.flaky_rerun = orig
print("test_tools_wait: OK")
