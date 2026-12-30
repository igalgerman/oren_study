# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5600 (24 Dec): a tool test ran over its time limit once, the pre-check asked for a fix, the fix round had nothing to change and the task was marked STUCK.
    With CI green on the same head the run goes to review; with CI still red it does not."""
    global R, json, steady, working
    R.head_oid_live = lambda pr: "a" * 40
    R.wait_tools_green = lambda *a, **k: "green"
    R.cur_repo = lambda: "o/r"
    for ci, want in (("SUCCESS", True), ("FAILURE", False)):
        R.pr_rest.view = lambda *a, ci=ci, **k: (0, json.dumps({"statusCheckRollup": [{"name": "tools", "status": "COMPLETED", "conclusion": ci}]}))
        got = R.fix_moot(706, 9, R.precheck.verdict_text(["CI check failed: tools"]), "RESULT: DONE", "", "a" * 40)
        assert got is want, (ci, got)
    steady(); working("the other work goes on")
