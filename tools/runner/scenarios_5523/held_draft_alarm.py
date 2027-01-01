# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6848 (30-31 Dec): two draft PRs held until a set date were warned as 'has not moved' although there was nothing to do."""
    global W
    import time, calendar
    now = calendar.timegm((2026, 12, 31, 12, 0, 0))
    held = {"number": 6513, "labels": [], "title": "t", "body": "Due: " + time.strftime("%Y-%m-%d %H:%M", time.localtime(now + 3600))}
    pr = {"number": 6737, "title": "t", "body": "Refs #6513", "headRefName": "lane/6513", "isDraft": True, "updatedAt": "2026-12-31T08:00:00Z"}
    quiet = lambda at: [k for k, _ in W.idle_alarms([held], [pr], at, None, 3) if k == "pr6737"]
    assert quiet(now) == [] and quiet(now + 3601) == ["pr6737"], (quiet(now), quiet(now + 3601))
