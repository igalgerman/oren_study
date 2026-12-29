# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6488: after the week % fell, the burn since the drop was split by the 24 h shares: the base burn came out far too high and the governor cut the workers."""
    global R, json
    import forecast
    now = 1_800_000_000.0
    since = now - 7200
    hist = [{"at": now - 10800, "week": 23, "busy": 2}, {"at": since, "week": 2, "busy": 2}, {"at": now, "week": 6, "busy": 2}]
    day = [{"entity": "#1 worker", "day_pct": 10.0}, {"entity": "orchestrator", "day_pct": 90.0}]
    window = [{"entity": "#1 worker", "day_pct": 90.0}, {"entity": "orchestrator", "day_pct": 10.0}]
    (R.RUNS / "usage_by_entity.json").write_text(json.dumps({"at": now, "rows": day, "window": {"since": since, "rows": window}}), encoding="utf-8")
    r = forecast.rates(hist, now, R.RUNS, save=False)
    assert r["source"] == "estimate" and abs(r["base_h"] - 0.2) < 1e-3 and abs(sum(r["by_cause"].values()) - 2.0) < 1e-3, r
