# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, ghcache, ...).
def scenario():
    """#5019 (24 Dec: #5749 #5721 #5789 #5688 blocked 'a test check is still running'): a slow GitHub budget refused the tests gate's reads and the wait took that
    for green. The gate waits for the running check and then lets the review start: no Blocked."""
    global R, ghcache
    import prfake
    running = {"state": "OPEN", "labels": [{"name": "pack"}], "body": "Fixes #7", "mergeable": "MERGEABLE", "files": [],
               "statusCheckRollup": [{"name": "tools", "workflowName": "tests", "status": "IN_PROGRESS", "conclusion": ""}]}
    green = {**running, "statusCheckRollup": [{"name": "tools", "workflowName": "tests", "status": "COMPLETED", "conclusion": "SUCCESS"}]}
    slept = []
    fake = prfake.gh(lambda: green if slept else running)
    def guarded(*a, **k):
        if a and a[0] == "api":
            ok, why = ghcache.read_allowed(["gh", "api", a[1], *a[2:]], "owner")
            if not ok: return 1, why
        return fake(*a, **k)
    R.gh = guarded
    ghcache.budget.observe("owner", 1500, 5000)      # 30% left: slow
    assert R.tests_gate(7, 5, sleep=slept.append, max_wait_s=1200) is None and len(slept) == 1, slept
