"""#2061/#3676/#5019: the tests gate: no reviewer starts while a test check of the PR head is pending. New code beside runner.py (#4912);
runner's names are read through _R() at call time."""
import json, sys
import precheck

def _R(): return sys.modules["runner"]

__all__ = ['tests_gate', 'wait_tools_green', 'LOW_BUDGET_STEP']

LOW_BUDGET_STEP = 5     # #5019: the tools wait polls this many times slower when the GitHub budget is low

def tests_gate(n, pr, log=None, sleep=None, max_wait_s=None):
    """#3676 cheap gates first: no reviewer starts while a test check of the head is pending. -> the pre-check FIX text (a red check or a failed rule: back to the worker, no
    review) or None (the tests are green: the review starts). Still pending after the wait -> TestsPending (#5544: held for the head, the review starts when the checks finish); nothing is ever reviewed on unknown-green tests.
    #5019: one wait budget for the whole gate: a check the pre-check read finds running (it started or restarted after the wait, or the wait could not read) is waited for, not held.
    The gate's reads guard the merge path (R.ghcache.merge_reads): slow budget mode does not refuse them."""
    R = _R()
    sleep = sleep or R.poll_sleep
    max_wait_s = int(R.CFG.get("precheck_wait_min", 20)) * 60 if max_wait_s is None else max_wait_s
    waited = 0
    def slept(s):
        nonlocal waited
        sleep(s); waited += s
    with R.ghcache.merge_reads():
        if first_express_review(n, pr, log): return R.precheck_text(n, pr, log, pending_ok=True)      # #6440: in parallel with the checks; the merge still needs both
        while True:
            if R.wait_tools_green(n, pr, log=log, sleep=slept, max_wait_s=max(max_wait_s - waited, 0)) == "timeout":
                raise R.TestsPending(f"the tests of PR #{pr} are still pending after the wait: no review is started (#3676)", pr)
            try: return R.precheck_text(n, pr, log)
            except R.TestsPending:
                if waited >= max_wait_s: raise
                slept(min(R.POLL_S, max_wait_s - waited))

def first_express_review(n, pr, log=None):
    """#6440: True when PR `pr` is not a draft, its issue is express and it has no review yet. Any failed read = False (the review waits for the checks, as before)."""
    R = _R()
    try:
        import review_log
        if any(r.get("pr") == int(pr) and r.get("kind") in ("review", "rereview") for r in review_log.rows(R.RUNS)): return False
        if "express" not in (precheck.issue_info(n, lambda c: R.gh(*c[1:], log=log)) or {}).get("labels", []): return False
        rc, out = R.pr_rest.view(pr, R.cur_repo(), ["isDraft"], lambda c: R.gh(*c[1:], log=log))
        return not rc and json.loads(out).get("isDraft") is False
    except Exception: return False

def wait_tools_green(n, pr, log=None, sleep=None, max_wait_s=None, step_s=60):
    """#2061/#3676: the review does not start while a test check (precheck.TEST_CHECKS) of the head is pending. Re-reads the live state every step_s (config `precheck_wait_min`, default 20; 0 = off).
    -> "green" (finished, or unreadable under a normal budget: the pre-check read still holds the review) or "timeout" (still pending, or never readable under a low budget:
    tests_gate() refuses to start the review, #3676). #5019: under a low budget an unreadable read is unknown, not "green": it is tried again. A red check is item 1 of precheck_text."""
    # #5019: the wait reads the NAMED checks live by REST (pr_rest.view, as precheck_text does): the shared cache's `pr view` holds one nameless rollup
    # state, which tests_pending cannot see as a running `tools` check, so the wait said green and the pre-check then blocked on the running check.
    R = _R()
    sleep = sleep or R.poll_sleep
    max_wait_s = int(R.CFG.get("precheck_wait_min", 20)) * 60 if max_wait_s is None else max_wait_s
    waited, seen = 0, False
    if max_wait_s: R.wait_note(n, "waiting_ci", "ci", {"pr": pr})      # #2471: waiting for the tools check
    try:
        while max_wait_s:
            rc, out = R.pr_rest.view(pr, R.cur_repo(), ["statusCheckRollup"], lambda c: R.gh(*c[1:], log=log))
            low = R.ghcache.budget.level() != "normal"
            if not rc and (out or "").strip():
                if not precheck.tests_pending(json.loads(out)): return "green"
                seen = True
            elif not low: return "green"
            if waited >= max_wait_s:
                R.log_to(log, f"[runner] #2061 #{pr}: tools check {'still pending' if seen else 'never readable'} after {waited // 60} min, no review starts"); return "timeout"
            step = step_s * LOW_BUDGET_STEP if low else step_s      # #2162/#5019: below 40% budget it polls 5x slower (bounded reads), it still waits
            step = min(step, max(max_wait_s - waited, step_s))
            sleep(step); waited += step
    except Exception as e:
        R.log_to(log, f"[runner] #2061 #{pr}: tools wait skipped: {e!r}")
    finally:
        if max_wait_s: R.wait_done(n, {"type": "ci", "result": "done"})      # #2471
    return "green"
