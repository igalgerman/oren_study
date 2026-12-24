# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    global CLOCK, R, WORLD, alarm_keys, minutes, working
    for n in (701, 702, 703, 704, 705): WORLD.add_run(n, extra=("manual",))      # started by hand, more than the cap
    minutes(5)
    lanes = R.governor_now(CLOCK[0])["lanes"]
    assert 5 > lanes, f"the case needs hand starts over the cap: {lanes} lanes"
    assert WORLD.workers() == [701, 702, 703, 704, 705], f"the pass started more on top of a full factory: {WORLD.workers()}"
    minutes(100)                             # long enough for the 1 h re-check of the usage warnings too
    assert WORLD.workers() == [701, 702, 703, 704, 705], WORLD.workers()
    working("hand starts")
    assert not alarm_keys(), f"#5548: hand runs fill the cap, yet: {alarm_keys()} {WORLD.alarms}"
