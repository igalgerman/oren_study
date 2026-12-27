# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5596 (24 Dec): one cloud start fails with 'read ECONNRESET': work is ready and lanes are free, so workers run again within minutes, not after 1 h."""
    global R, minutes, working
    R.record_refusal(701, "read ECONNRESET")
    minutes(6); working("after one network reset")
