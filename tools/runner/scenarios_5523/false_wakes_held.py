# Run by ../test_5523_scenarios.py, inside its namespace (R, DIR, ...).
def scenario():
    """#6546 (29 Dec, 189 orchestrator wake-ups in 24 h): a task held on purpose still ran the stuck ladder to its alarm (#6019), and a fix round started
    by hand did not count, so its red PR was 'no fix run' (PR #6414). Held work stays quiet; the same task without its hold still wakes."""
    import time, stuck_ladder as S
    hold = {"number": 6019, "labels": [{"name": "blocked"}], "body": "Hold: a supervised session"}
    assert S.on_purpose(hold, set(), time.time()), "a held task is not seen as held"
    assert not S.on_purpose({"number": 6019, "labels": [], "body": "x"}, set(), time.time()), "a plain task is taken as held"
    head = "a" * 40
    import fixlock
    assert not fixlock.running(6411, head)
    assert fixlock.take(6411, head, "cloud-fix by hand")[0] and fixlock.running(6411, head), "the hand fix round does not count"
    fixlock.release(6411, head, "cloud-fix by hand")
