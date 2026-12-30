# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5915 (25 Dec, #5881 and #5314): 161 queued runs, every new task and every merge of main into a PR added more and the reviews stopped on pending tests.
    While the queue is over the limit no new task starts, one line says why; a shorter queue and the work starts by itself."""
    global CLOCK, R, json, steady, working, minutes, WORLD, alarm_keys
    steady()
    import ci_queue
    queued, told = {"n": 161}, []
    R.ci_queue_why = lambda: ci_queue.why(R, CLOCK[0], lambda: queued["n"])
    R.tell_orchestrator = told.append
    for n in list(WORLD.windows): WORLD.finish(int(n[4:]))
    R.find_pr = lambda n: None
    left = dict(WORLD.issues)
    minutes(30)
    assert not WORLD.workers(), WORLD.workers()
    assert [t for t in told if "CI queue" in t] == [t for t in told if "161 queued" in t] and len(told) >= 1, told
    assert sum("CI queue" in t for t in told) == 1, told
    assert any(r == "STARVE" and "CI-QUEUE" in m for r, _, m in WORLD.alarms), WORLD.alarms      # the idle alarm names the real reason
    assert not any(k.startswith(("ALL-PICKS", "WATCHDOG")) for k in alarm_keys()), alarm_keys()
    # #6427: one urgent task and one ordinary task while the queue is still long: the urgent one starts, the ordinary one waits
    urgent, ordinary = sorted(WORLD.issues)[-1], sorted(WORLD.issues)[0]
    WORLD.issues[urgent]["labels"] = ["ready-for-agent", "pack", "main-red"]
    minutes(15)
    assert WORLD.workers() == [urgent] and "ready-for-agent" in WORLD.issues[ordinary]["labels"], (WORLD.workers(), urgent)
    WORLD.finish(urgent)
    queued["n"] = 3
    minutes(15); working("the queue is short again")
