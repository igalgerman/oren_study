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
    # 4. reopened (#5749 #5721 #5789 #5688): the wait said "green" without having seen the checks, then the pre-check read blocked.
    R.ghcache.budget.level = orig[1]
    def guarded(d):
        """The fake refuses a read as the real gh() does: ghcache.read_allowed (the slow-mode gap between two reads of one caller)."""
        def fake(*a, **k):
            if a and a[0] == "api":
                ok, why = R.ghcache.read_allowed(["gh", *a], "owner")
                if not ok: return 1, why
            return d(*a, **k)
        return fake
    R.ghcache.budget.observe("owner", 1500, 5000)          # 30% left: 'slow'
    assert R.ghcache.budget.level("owner") == "slow"
    seq = [RUNNING, GREEN]; calls = []; sl = []
    R.gh = guarded(live(seq, calls))
    assert R.tests_gate(7, 5, sleep=sl.append, max_wait_s=1200) is None and len(sl) == 1, f"slow budget: the gate's own reads are not refused, it waits for the check: {sl}"
    calls = []; sl = []; R.gh = guarded(prfake.gh(RUNNING, stale=CACHED, calls=calls))
    try: R.tests_gate(7, 5, sleep=sl.append, max_wait_s=1200); raise AssertionError("slow budget: no review on a pending check")
    except R.Blocked as e: assert "#3676" in str(e), e
    assert views(calls) <= 6, views(calls)

    # 5. one unreadable read in the wait, then a running check at the pre-check read: waits, no Blocked
    R.ghcache.budget.level = lambda: "normal"
    seq = [RUNNING, GREEN]; calls = []; sl = []; left = {"n": 1}
    inner = live(seq, calls)
    def flaky_read(*a, **k):
        if a and a[0] == "api" and left["n"]: left["n"] -= 1; return 1, "GitHub budget guard: refused"
        return inner(*a, **k)
    R.gh = flaky_read
    assert R.tests_gate(7, 5, sleep=sl.append, max_wait_s=1200) is None, "review starts once the check is readable and green"
    assert len(sl) == 1, f"the wait could not read, the pre-check saw it running: it waits, no Blocked: {sl}"

    # 6. the check restarts between the wait and the pre-check read (a new merge of main): keep waiting, no Blocked
    seq = [GREEN, RUNNING, RUNNING, GREEN]; calls = []; sl = []
    R.gh = live(seq, calls)
    assert R.tests_gate(7, 5, sleep=sl.append, max_wait_s=1200) is None, "no Blocked for a check that restarted"
    assert sl, "it waited"
    # ... and it stays bounded: a pre-check that always sees it pending blocks after the full wait
    calls = []; sl = []; R.gh = prfake.gh(RUNNING, stale=CACHED, calls=calls)
    real_wait = R.wait_tools_green; R.wait_tools_green = lambda *a, **k: "green"
    try: R.tests_gate(7, 5, sleep=sl.append, max_wait_s=600); raise AssertionError("must block in the end")
    except R.Blocked as e: assert "#3906" in str(e), e
    finally: R.wait_tools_green = real_wait
    assert sum(sl) == 600, sl

    # 7. critical budget: the gate is never readable -> no review on unknown tests, and the reads stay bounded
    R.ghcache.budget.level = orig[1]
    R.ghcache.budget.observe("owner", 500, 5000)
    assert R.ghcache.budget.level("owner") == "critical"
    R.ghcache.budget.level = lambda *a, level=orig[1]: level("owner")     # the runner's own level read
    calls = []; sl = []; tried = []
    refuse = guarded(prfake.gh(RUNNING, stale=CACHED, calls=calls))
    R.gh = lambda *a, **k: (tried.append(a), refuse(*a, **k))[1]
    try: R.tests_gate(7, 5, sleep=sl.append, max_wait_s=1200); raise AssertionError("critical: no review on unknown tests")
    except R.Blocked as e: assert "#3676" in str(e), e
    assert len(tried) <= 6 and not views(calls), (len(tried), sl)
finally:
    R.gh, R.ghcache.budget.level, R.flaky_rerun = orig
print("test_tools_wait: OK")
