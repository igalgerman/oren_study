# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5699: after the move the credit lane was off on the server with credit left, and nothing said so: the watchdog tick now tells the owner once per cycle."""
    global CLOCK, R, W
    import owner_push
    sent = []
    owner_push.send = owner_push.phone_push = lambda text, *a, **k: (sent.append(text), 1)[1]
    R.CFG["credit_review"] = {"enabled": False, "autoreload_off_confirmed": False, "credit_day": 29, "credit_monthly_usd": 200}
    for _ in range(3):
        W.credit_watch_tick(); CLOCK[0] += 3600
    assert len([t for t in sent if "credit is left" in t]) == 1, sent
