# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6691 (30 Dec): the watchdog still wrote 387 slow step lines an hour; lane_count_tick was in the top 5 and split the ready work (GitHub reads per task)
    every minute. Unchanged work is split at most once in 5 minutes, a changed task at the next tick, and the work goes on."""
    global steady, working, minutes, WORLD
    steady()
    import health, inspect
    stamp, split, real = ["2026-12-01T00:00:00Z"], [], health.ready_split
    opened = WORLD.open
    WORLD.open = lambda: [{**i, "updatedAt": stamp[0]} for i in opened()]
    def count(*a, **k):
        if any(f.function == "lane_count_tick" for f in inspect.stack()): split.append(1)
        return real(*a, **k)
    health.ready_split = count
    minutes(20)
    assert 1 <= len(split) <= 6, len(split)
    seen = len(split)
    stamp[0] = "2026-12-02T00:00:00Z"
    minutes(1)
    assert len(split) == seen + 1, (len(split), seen)
    working("the lanes go on")
