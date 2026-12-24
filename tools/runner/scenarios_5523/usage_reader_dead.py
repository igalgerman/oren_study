# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    global WORLD, alarm_keys, minutes, steady, working
    for n in steady(): WORLD.finish(n)
    WORLD.reader = False                     # the reading goes stale and never comes back
    minutes(90)
    working("a dead usage reader holds the floor")
    usage = [k for k in alarm_keys() if k.startswith("USAGE-")]
    assert usage == ["USAGE-READ-STUCK usage"], f"#5548: a dead reader is ONE usage-reading alarm: {alarm_keys()} {WORLD.alarms}"
    over = lambda: {"LANES-COUNT lanes", "GOVERNOR-OVER-ALLOWED governor"} & set(alarm_keys())
    assert not over(), f"#5590: over-cap alarm for runs started before the reading went stale: {WORLD.alarms}"
    WORLD.issues[799] = {**WORLD.issues[WORLD.workers()[0]], "number": 799, "labels": ["pack", "P1"]}
    WORLD.add_run(799); minutes(30)          # a run started while stale, over the floor: still alarmed
    assert over() == {"LANES-COUNT lanes", "GOVERNOR-OVER-ALLOWED governor"}, f"#5590: {alarm_keys()} {WORLD.alarms}"
