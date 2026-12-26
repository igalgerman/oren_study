# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5687 (24 Dec): the passes took ever longer: every pick round of a fill refused the same heads again (the same lines about 30 times in 46 minutes)."""
    global R, WORLD, contextlib, io, working
    with R.FileLock("issue-701"):
        WORLD.usage()
        with contextlib.redirect_stdout(io.StringIO()): R.run_pass()
    log = (R.RUNS / "runner.log").read_text(encoding="utf-8").splitlines()
    working("a locked head does not stop the fill"); assert sum("pick #701 refused" in l for l in log) == 1, log
