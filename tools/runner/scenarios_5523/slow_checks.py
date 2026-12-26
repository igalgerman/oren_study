# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5486 (23 Dec): the start checks run out of time, work is ready and the lanes stay empty: the pass records TIME-LIMIT and ONE idle alarm says it within 10 minutes."""
    global R, WORLD, alarm_keys, json, minutes, steady
    for n in steady(): WORLD.finish(n)
    R.FILL_CHECK_S = 0                                         # the time limit of the start checks is used up before the first pick is read
    R.cache_fresh = lambda n: False                            # and the cache does not clear the unread ones
    (R.RUNS / "idle_alarm.json").unlink(missing_ok=True)      # a fresh idle clock (#5527: it is on disk)
    minutes(12)                                                # 10 min after the first idle tick
    assert not WORLD.workers(), WORLD.workers()
    d = json.loads((R.RUNS / "pass.json").read_text(encoding="utf-8"))
    assert d.get("code") == "TIME-LIMIT", d
    assert any(r == "STARVE" and "TIME-LIMIT" in t for r, _, t in WORLD.alarms), f"{alarm_keys()} {WORLD.alarms}"
