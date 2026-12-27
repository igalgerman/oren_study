# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5596 (25 Dec): one cloud create fails with 'timeout of 15000ms exceeded': the other ready work runs again within minutes; the issue whose session may be alive is not started again."""
    global R, WORLD, minutes, working
    err = "Error: Cloud session create failed: timeout of 15000ms exceeded"
    assert R.hold_lost(701, err)
    minutes(6); working("after one timed-out create"); assert 701 not in WORLD.workers(), WORLD.workers()
