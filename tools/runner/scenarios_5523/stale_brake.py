# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5498 (23 Dec): the reading goes stale while the pace is far ahead: the pace brake never takes a decision without a reading to 0."""
    global CLOCK, R, W, WORLD, iso, json, steady, working
    for n in steady(): WORLD.finish(n)
    WORLD.reader = False; CLOCK[0] += 20 * 60
    (R.RUNS / "usage.json").write_text(json.dumps({"at": iso(CLOCK[0] - 20 * 60)}), encoding="utf-8")
    (R.RUNS / "pace.json").write_text(json.dumps({"level": "far", "diff": 10, "far": 7, "target": 10, "at": CLOCK[0], "brake_until": CLOCK[0] + 3600}), encoding="utf-8")
    (R.RUNS / "governor.json").write_text(json.dumps({"at": CLOCK[0] - 20 * 60, "lanes": 1, "stop": False, "why": "w"}), encoding="utf-8")
    W.check_lanes(WORLD.terms())
    working("a stale reading with the brake on")
