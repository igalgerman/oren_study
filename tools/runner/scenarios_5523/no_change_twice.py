# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6430 (#2540, 28 Dec): the second run in a row that ended `RESULT: DONE no change needed: <reason>` was blocked as no progress before its result was read."""
    global R, steady, working
    steady()
    R.find_pr, R.branch_of = lambda n: None, lambda n: f"lane/{n}"
    R.run = lambda *a, **k: (0, "")
    res = "RESULT: DONE no change needed: every cause of the alarm is already fixed on main"
    stops = []
    R.hold_rules.STOP = lambda n, why: stops.append(why) or "replanned"      # the at-cap flow itself is not under test
    for _ in range(2): R.hold_rules.worker_ran(R, 706, "Health regression: F3", res)
    assert not stops, stops
    steady(); working("the other work goes on")
