# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    global CLOCK, WORLD, alarm_keys, minutes, steady, working
    for n in steady(): WORLD.finish(n)
    CLOCK[0] += 3 * 3600                     # asleep 3 h: no tick, no reading; the runs ended meanwhile
    WORLD.reader = False; minutes(1)         # awake: the watchdog ticks before the panel has read again (the 23 Dec order)
    WORLD.reader = True; minutes(10)
    working("after the sleep")
    assert any("PC was off" in t for t in WORLD.notes), WORLD.notes
    assert not alarm_keys(), f"#5548: an alarm for the slept time: {alarm_keys()} {WORLD.alarms}"
    import usage_alarms as UA                # the burn windows: a long sleep is inside them, so BEHIND / PACE would measure the sleep
    found = [(r, "t", False) for r in ("STALE", "BEHIND", "PACE", "UNDERUSE")]
    rules = lambda since: [r for r, _, _ in UA.after_sleep(found, CLOCK[0] - since, CLOCK[0])]
    assert rules(60) == ["UNDERUSE"] and rules(3600) == ["STALE", "UNDERUSE"] and rules(86400) == ["STALE", "BEHIND", "PACE", "UNDERUSE"], [rules(60), rules(3600), rules(86400)]
