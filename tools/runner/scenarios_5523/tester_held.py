# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6245 (26 Dec, the live game stopped on Cloudflare's daily limit): no tester may play a Cloudflare preview. The reviewed PR waits, the other work runs,
    and the PR is due again by itself once the tester gets a local preview."""
    global CLOCK, R, steady, time, working
    import calendar, tester as T
    steady()
    n, sha, site = 706, "a" * 40, ["https://pr-7.oren-game.pages.dev"]
    T.preview_url, R.head_oid_live = lambda pr: site[0], lambda pr: sha
    CLOCK[0] = max(CLOCK[0], calendar.timegm((2026, 12, 27, 0, 0, 0)))
    info = {"pr": 7, "sha": sha, "verdict": "VERDICT: PASS", "mergeable": "MERGEABLE", "test": ""}
    try: R.remote_tester(n, 7, "T2", lambda *a, **k: 1 / 0, None, None, time.time); raise AssertionError("a tester started")
    except R.TesterHeld as e: R.tester_wait(n, "pack", e, None)
    working("one held test does not stop the others")
    assert R.held_tester(n, info)
    site[0] = "http://localhost:8788"
    assert not R.held_tester(n, info) and not R._held_file(n)
