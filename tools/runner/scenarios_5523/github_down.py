# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    global WORLD, minutes, one_alarm, steady, working
    for n in steady(): WORLD.finish(n)
    WORLD.github = "down"; minutes(45)
    one_alarm("GitHub down 45 min")
    WORLD.github = "ok"; minutes(70)         # the longest backoff wait is 1 h
    working("GitHub is back")
