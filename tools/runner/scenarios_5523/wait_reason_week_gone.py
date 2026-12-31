# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6592 (31 Dec 01:00): the week budget was gone, `why` said wait until the weekly reset, and the waiting sentence named the end of the 1 h brake."""
    global CLOCK, R, WORLD, json, minutes
    R.measured_rates = lambda hist, now: {"base_h": 1.0, "cost": 0.3, "busy": 1.0, "source": "measured"}
    WORLD.week = 85.0; minutes(45)
    gv = json.loads((R.RUNS / "governor.json").read_text(encoding="utf-8"))
    said, z = gv.get("wait_text", ""), gv.get("budget_zero") or {}
    assert z and not z["enough"] and "wait until the weekly reset" in gv["why"], f"the week budget is gone: {gv.get('why')!r} {z}"
    assert "for one more: the weekly reset must come (" in said and said in gv["line"], f"the sentence names the reset: {said!r}"
