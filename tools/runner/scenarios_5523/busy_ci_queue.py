# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5544 (24 Dec, #5529 and #5507): a busy CI queue: a review waits for its tests. Nothing is blocked, the other work runs, a long wait raises ONE line with
    the queue length, and the review is due again by itself once the checks finish."""
    global CLOCK, R, json, steady, working
    steady()
    n, sha, told, state = 706, "a" * 40, [], {"status": "QUEUED"}
    R.tell_orchestrator, R.head_oid_live = told.append, lambda pr: sha
    R.resume_lookup = lambda k: {"pr": 7, "sha": sha, "verdict": "", "mergeable": "MERGEABLE"} if k == n else None
    R.pr_rest.view = lambda *a, **k: (0, json.dumps({"headRefOid": sha, "statusCheckRollup": [{"name": "tools", "status": state["status"]}]}))
    R.tests_wait(n, "pack", R.TestsPending("pending", 7), None)
    held = lambda: R.held_tests(n, R.resume_lookup(n))      # what open_pr_resumes / pr_waits ask (both stubbed in this harness; test_5544 runs them)
    for _ in range(5):
        CLOCK[0] += 3600; assert held()
    assert len(told) == 1 and "CI queue" in told[0], told
    working("one held review does not stop the others")
    state["status"] = "COMPLETED"; CLOCK[0] += 120
    assert not held() and not R._resume_file(n, "tests_hold").exists()
