# Run by ../test_5523_scenarios.py in its shared test namespace.
def scenario():
    """#5661 (26 Dec): the inbox skipped the same 'late task' push (its terminal was active) and was handed it about six times in a row. Now each session is
    asked once, the alert never counts as delivered, and the watchdog's next tries stay quiet."""
    global CLOCK, R, WORLD, minutes, working
    import owner_push as OP
    asked = []
    def hc(*a, **k):
        asked.append(a[1]); OP.mark(a[1], OP.alert_id("late task #6183"), "skipped", now=CLOCK[0]); return 0, ""
    R.RUNS.mkdir(parents=True, exist_ok=True)
    got = []
    for _ in range(60): CLOCK[0] += 60; got.append(OP.phone_push("late task #6183", hc=hc, log=lambda m: None, now=CLOCK[0]))
    assert asked == ["inbox", "orchestrator"] and not any(got), (asked, got)
    WORLD.usage(); minutes(10); working("the factory goes on")
