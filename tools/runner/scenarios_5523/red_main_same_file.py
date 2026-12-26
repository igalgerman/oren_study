# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5576 (23 Dec): the one-line fix of a red main waited for a running task on the same file. It starts at once."""
    global WORLD, minutes, steady
    n, other = steady()[:2]
    body = WORLD.issues[n]["body"] = "edit tools/x.py\n\n## Acceptance\n- [ ] `x` ends with y\n"
    WORLD.issues[799] = {**WORLD.issues[n], "number": 799, "labels": ["ready-for-agent", "pack", "P0", "main-red"], "body": body}
    WORLD.finish(other)      # one lane is free; the task on the same file still runs
    minutes(3)
    assert 799 in WORLD.workers() and n in WORLD.workers(), f"the red-main fix waits: {WORLD.workers()}"
