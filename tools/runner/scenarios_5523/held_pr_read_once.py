# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6591 (29 Dec): 331 slow step lines an hour; check_lanes asked GitHub about the same waiting PR every minute. An unchanged waiting task is read once
    in 5 minutes, a changed one at the next check, and the other work goes on."""
    global R, json, steady, working, minutes, WORLD
    steady()
    for n in list(WORLD.windows): WORLD.finish(int(n[4:]))
    held = sorted(WORLD.issues)[0]
    stamp, pushed, asked = ["2026-12-01T00:00:00Z"], ["aaa"], []
    opened = WORLD.open
    WORLD.open = lambda: [{**i, "updatedAt": stamp[0]} if i["number"] == held else i for i in opened()]
    import inspect, startup      # the shared cache holds the held task's open PR
    startup._cache = lambda: {"prs": [{"number": 9, "headRefName": f"lane/{held}", "headRefOid": pushed[0], "updatedAt": stamp[0], "isDraft": False, "body": ""}]}
    def waits(n, *a, **k):      # count the start check's reads only (it goes through watchdog.reused): other steps and the runner pass read on their own
        if n == held and {"reused", "check_lanes"} <= {f.function for f in inspect.stack()}: asked.append(n)
        return n == held
    R.pr_waits = waits
    minutes(20)
    assert 1 <= asked.count(held) <= 5, asked.count(held)
    working("the other tasks start")
    seen = asked.count(held)
    pushed[0] = "bbb"
    minutes(2)
    assert asked.count(held) > seen, (asked.count(held), seen)
