# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    global WORLD, alarm_keys, minutes, steady, working
    started = steady()
    for n in started: WORLD.finish(n)
    minutes(5); working("free lanes are refilled"); assert not set(started) & set(WORLD.workers())
    assert not alarm_keys(), alarm_keys()
