# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6186 (30 Dec): the plan's `agy usage --json` held a weekly window only; the whole reading was thrown away: no start, and the "usage unknown" alarm."""
    global CLOCK, R
    import agy_launch as A, provider_run as X
    reply = {"command": {"data": {"groups": [{"buckets": [{"id": "gemini-weekly", "window": "weekly", "remaining_fraction": 0.75, "reset_time": "2099-01-01T00:00:00Z"}]}]}}}
    on = {"providers": {"agy": {"enabled": True, "stop_pct": 50, "limit_pct": 60, "five_hour_limit": 90}}}
    said = []
    for hours in (0, 3):
        now = CLOCK[0] + hours * 3600
        X.agy_watch(R, said.append, now=now, raw=on, usage={"agy": A.limits(reply, now)}, events=[], os_name="posix")
    assert not said, said
