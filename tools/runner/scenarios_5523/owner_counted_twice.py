# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6488: the owner's heavy use sat in the base burn and again in the kept busy-day points: the forecast came out too high and the governor cut the workers."""
    global R, json
    import forecast, owner_days
    now = 1_800_000_000.0
    hist = [{"at": now - 72000, "week": 10, "busy": 2}, {"at": now, "week": 30, "busy": 2}]      # 1 %/h
    rows = [{"entity": "#1 worker", "day_pct": 20.0}, {"entity": "owner-session", "day_pct": 80.0}]      # the owner: 0.8 %/h
    (R.RUNS / "usage_by_entity.json").write_text(json.dumps({"at": now, "rows": rows}), encoding="utf-8")
    (R.RUNS / owner_days.NAME).write_text(json.dumps({f"2026-12-{d}": {"pts": 2.4, "hour": 23} for d in (20, 21, 22)}), encoding="utf-8")      # a normal day
    r = forecast.rates(hist, now, R.RUNS, save=False, cfg={})
    (R.RUNS / owner_days.NAME).unlink()
    assert abs(r["base_h"] - 0.1) < 1e-3 and abs(sum(r["by_cause"].values()) - 1.0) < 1e-3, r
