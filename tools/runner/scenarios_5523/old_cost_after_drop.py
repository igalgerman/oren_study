# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6455: after the week % fell, the cost learned on the old limit was still used (and then a 0.7 measured weeks ago): the lane count rested on a wrong unit."""
    global R, json
    import forecast, limits
    now = 1_800_000_000.0
    hist = [{"at": now - 7200, "week": 23}, {"at": now - 3600, "week": 2}]
    (R.RUNS / forecast.SAVED).write_text(json.dumps({"at": now - 9000, "cost": 0.1, "base_h": 0.05}), encoding="utf-8")
    r = forecast.rates(hist, now, R.RUNS, save=False)
    assert r["source"] == "estimate" and r["cost"] == forecast.DEFAULT_COST, r
    assert limits.summary({"rates": r}, hist, now, 97.0, {})["estimate"]
