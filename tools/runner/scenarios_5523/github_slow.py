# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    global WORLD, alarm_keys, minutes, one_alarm, steady, working
    for n in steady(): WORLD.finish(n)
    WORLD.github = "slow"; minutes(12)
    if not WORLD.workers(): assert len(alarm_keys()) <= 1, alarm_keys()
    minutes(20)
    if not WORLD.workers(): one_alarm("GitHub slow 30+ min")
    WORLD.github = "ok"; minutes(70)
    working("GitHub is fast again")
