# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#3993 a replay of two weeks with made-up burn (the real samples are private): the real governor pass every hour, its count burns the meter, always ready work.
    The first week starts on a far too high saved cost of the week before. Both weeks must end near 100%, and no day may pass without a worker."""
    global CLOCK, R, WORLD, json
    BASE, LANE, STEP = 0.2, 0.25, 3600     # the true %/h: everything else, one worker
    R.CFG["usage_double_until"] = ""
    start, used, lanes, sofar = CLOCK[0], 0.0, 0, []
    (R.RUNS / "usage_hist.jsonl").write_text(json.dumps({"at": start - 1800, "week": 97.0, "busy": 1}) + "\n", encoding="utf-8")
    (R.RUNS / "gov_rates.json").write_text(json.dumps({"at": start - 9 * 3600, "base_h": 0.72, "cost": 1.75, "busy": 1.0, "source": "measured"}), encoding="utf-8")
    ends = []
    for week in range(2):
        begin, used, per_day = start + week * 7 * 86400, 0.0, [0] * 7
        WORLD.week_reset = begin + 7 * 86400
        for i in range(7 * 24):
            CLOCK[0] = begin + i * STEP + 60
            WORLD.week = float(int(used)); WORLD.five = 10.0; WORLD.usage()      # the meter reads whole points
            sofar = [x for x in sofar if x[0] > CLOCK[0] - 86400]
            def table(since):
                work = sum(x[1] for x in sofar if x[0] >= since); rest = sum(x[2] for x in sofar if x[0] >= since)
                return [{"entity": "#1 worker", "day_pct": work}, {"entity": "orchestrator", "day_pct": rest}]
            drop = __import__("limits").epoch([json.loads(l) for l in (R.RUNS / "usage_hist.jsonl").read_text(encoding="utf-8").splitlines()], CLOCK[0], R.CFG)[0]
            (R.RUNS / "usage_by_entity.json").write_text(json.dumps({"at": CLOCK[0], "rows": table(0), "window": {"since": drop, "rows": table(drop or 0)}}), encoding="utf-8")
            lanes = R.governor_pass(lanes, now=CLOCK[0], ready=30, waiting=30)["lanes"]
            per_day[i // 24] += lanes > 0
            work, rest = LANE * lanes * STEP / 3600, BASE * STEP / 3600
            sofar.append((CLOCK[0], work, rest)); used += work + rest
        ends.append(round(used, 1))
        assert min(per_day) >= 6, f"week {week + 1}: hours with a worker per day {per_day}"
    print("weeks end at", ends)
    assert all(90 <= e <= 101 for e in ends), ends
