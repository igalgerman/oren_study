# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6817 (31 Dec 11:18-11:48): outside callers emptied the owner login's GitHub hour and nobody was told before it was empty."""
    global CLOCK, R, W, json
    import budget, budget_watch as BW
    sent, real = [], W._send_to
    W._send_to = lambda who, text: sent.append((who, text))
    try:
        reset = int(CLOCK[0]) + 1800
        answer = json.dumps({"resources": {"core": {"limit": 5000, "used": 3100, "remaining": 1900, "reset": reset}}})
        budget.log_login(budget.login_reading(0, answer), {"local": [], "cloud": [11]}, now=CLOCK[0])
        W._bwatch["last"] = 0.0; W.budget_watch_tick()
        W._bwatch["last"] = 0.0; W.budget_watch_tick()
    finally: W._send_to = real
    got = [t for who, t in sent if who == "orchestrator" and "past half" in t]
    assert len(got) == 1 and "3100/5000" in got[0] and "#11" in got[0], f"one warning for the hour: {sent}"
