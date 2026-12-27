# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    global WORLD, alarm_keys, minutes, steady, tick, working
    stuck = steady()
    for n in stuck[1:]: WORLD.finish(n)
    minutes(5)
    before = set(WORLD.workers())
    n = stuck[0]                             # its hook hangs: the window lives, its files never move again
    for _ in range(200):
        tick()
        for m in before - {n}: WORLD.finish(m)
        before = set(WORLD.workers())
    working("one stuck session does not stop the others")
    assert n in WORLD.workers()
    assert [k for k in alarm_keys() if k == f"STUCK run-{n}"], alarm_keys()
    assert sum(1 for r, s, _ in WORLD.alarms if (r, s) == ("STUCK", f"run-{n}")) <= 2, "first alarm + one 'still stuck'"
