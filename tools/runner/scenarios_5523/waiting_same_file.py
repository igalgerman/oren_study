# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5670 (24 Dec): 1 lane coded of 7-9 while ready tasks waited for the files of finished runs that only waited for review / merge."""
    global R, WORLD, minutes, steady
    n, other = steady()[:2]
    body = WORLD.issues[n]["body"] = "edit tools/x.py\n\n## Acceptance\n- [ ] `x` ends with y\n"
    WORLD.issues[799] = {**WORLD.issues[n], "number": 799, "labels": ["ready-for-agent", "pack", "P0"], "body": body}
    WORLD.finish(other); minutes(3)
    assert 799 not in WORLD.workers(), f"a coding run keeps its files: {WORLD.workers()}"
    R.mark_pass(n, kick=lambda: None); minutes(3)
    assert 799 in WORLD.workers(), f"the waiting run still holds its file: {WORLD.workers()}"
