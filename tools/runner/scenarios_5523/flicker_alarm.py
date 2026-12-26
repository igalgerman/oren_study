# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5700 (24 Dec): STOPPED and IDLE go off and on in turns all day: the watchdog's governor-agent step wakes the model once for each, not at every return."""
    global CLOCK, R, W, WORLD, json, steady
    import gov_agent as A
    woken = []
    def spawn(why):      # the real run, with a fake model, in this process
        woken.append(why)
        A.run(why, R.RUNS, R.CFG, CLOCK[0], asker=lambda t, c: (True, '{"actions": [], "expect": {}}'), tell=lambda t: None)
    A._spawn = spawn
    W.importlib.reload = lambda m: m      # the step reloads gov_agent, which would drop the fake model
    steady()
    for hour in range(12):
        CLOCK[0] += 3600; WORLD.usage()
        (R.RUNS / "usage_alarms.json").write_text(json.dumps({"active": ["IDLE" if hour % 2 else "STOPPED"]}), encoding="utf-8")
        W.gov_agent_tick()
    assert [sum(a in w for w in woken) for a in ("STOPPED", "IDLE")] == [1, 1], woken
