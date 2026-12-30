# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6592 (29 Dec 20:49): the week paid one worker, ready tasks waited, and no line said why or what would change it."""
    global CLOCK, R, WORLD, json, minutes
    R.measured_rates = lambda hist, now: {"base_h": 0.1, "cost": 0.3, "busy": 1.0, "source": "measured"}
    (R.RUNS / "governor.json").write_text(json.dumps({"at": CLOCK[0] - 20 * 60, "lanes": 1, "stop": False, "why": "w", "budget_zero_capped": CLOCK[0] - 1800}), encoding="utf-8")
    WORLD.week = 85.0; minutes(45)
    gv = json.loads((R.RUNS / "governor.json").read_text(encoding="utf-8"))
    said = gv.get("wait_text", "")
    assert "ready tasks wait" in said and "for one more: " in said and said in gv["line"] and said in gv["text"], f"waiting work is explained: {said!r} {gv.get('line', '')[:400]}"
