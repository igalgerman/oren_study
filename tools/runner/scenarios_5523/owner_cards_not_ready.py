# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, minutes, tick, ...).
def scenario():
    """#6839 (31 Dec): no ready task, two open PRs waiting on the owner's merge card: IDLE-HELD said '2 ready issue(s) cannot start, main holder: none'. Now: silent."""
    global R, W, WORLD, minutes, alarm_keys
    import stats
    stats.owner_wait_prs = lambda prs, state: {901, 902}
    for i in WORLD.issues.values(): i["labels"] = ["blocked", "pack", "P1"]
    sent = []
    W._alarm_send = lambda rule, subject, text, info, every: sent.append((rule, text))      # IDLE-HELD is info only: the shared world drops those
    minutes(90)
    assert not WORLD.workers(), WORLD.workers()
    held = [a for a in sent if "IDLE-HELD" in a[0]]
    assert not held, held
