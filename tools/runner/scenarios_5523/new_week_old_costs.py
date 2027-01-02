# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#3993 (2 Jan 17:07 to 18:05): the week had just started, 1% used, and the saved base burn of the old week made the forecast end over 100%: 0 workers with 13 ready tasks."""
    global CLOCK, R, WORLD, json, minutes
    start = CLOCK[0] - 3600
    WORLD.week, WORLD.week_reset = 1.0, start + 7 * 86400
    rows = [{"at": start - 7200 + i * 1800, "week": 93.0, "busy": 1} for i in range(4)] + [{"at": start + 600, "week": 0.0, "busy": 0}]
    (R.RUNS / "usage_hist.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows), encoding="utf-8")
    saved = {"at": start - 9 * 3600, "base_h": 0.72, "cost": 0.7, "busy": 1.0, "total_h": 1.4, "lane_h": 0.7, "by_cause": {"unknown": 0.45, "control": 0.27, "work": 0.7}, "source": "measured"}
    (R.RUNS / "gov_rates.json").write_text(json.dumps(saved), encoding="utf-8")
    minutes(10)
    gv = json.loads((R.RUNS / "governor.json").read_text(encoding="utf-8"))
    assert gv["rates"]["source"] == "estimate" and gv["rates"]["at"] < start, gv["rates"]
    assert WORLD.workers() and "budget_zero" not in gv, f"an estimate alone holds no worker of a new week: {WORLD.workers()} {gv['why']}"
