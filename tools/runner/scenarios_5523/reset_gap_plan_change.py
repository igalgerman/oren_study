# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6711 (30 Dec): for minutes after a 5-hour reset the reading held only the weekly window: read as a plan change, older costs were dropped and the lanes rested on the 0.70 default."""
    import limits
    now = 1_800_000_000.0
    both, week = [{"kind": "seven_day"}, {"kind": "five_hour"}], [{"kind": "seven_day"}]
    hist = [{"at": now - m * 60, "buckets": b} for m, b in ((200, both), (100, both), (49, week), (43, week), (42, both), (0, both))]
    assert limits.plan_changed(hist, now) is None and limits.epoch(hist, now) == (None, "")
