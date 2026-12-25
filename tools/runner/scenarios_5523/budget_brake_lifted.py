# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5995 (25 Dec 12:33): the 1 h budget-0 brake was used up, the forecast had room again, and one worker ran until midnight while 6 to 7 tasks were startable."""
    global CLOCK, R, WORLD, json, minutes
    R.measured_rates = lambda hist, now: {"base_h": 0.1, "cost": 0.3, "busy": 1.0, "source": "measured"}
    brake = lambda: (R.RUNS / "governor.json").write_text(json.dumps({"at": CLOCK[0] - 20 * 60, "lanes": 1, "stop": False, "why": "w", "budget_zero_capped": CLOCK[0] - 1800}), encoding="utf-8")
    WORLD.week = 85.0; brake(); minutes(30)
    assert len(WORLD.workers()) == 1, f"no room in the week: the floor worker only: {WORLD.workers()}"
    WORLD.week = 20.0; minutes(30)
    assert len(WORLD.workers()) > 1, f"the forecast has room: {WORLD.workers()} {(R.RUNS / 'governor.json').read_text(encoding='utf-8')[:600]}"
