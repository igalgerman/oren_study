# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6691 (30 Dec): reap_tick was in the top 5 slow steps: it read 300 issues of all states every pass. It asks only about the live run windows
    (the shared open list), and the work goes on."""
    global R, steady, working, minutes
    steady()
    import inspect
    seen, real = [], R.gh
    def gh(*a, **k):
        if a[:2] == ("issue", "list") and any(f.function == "reap_tick" for f in inspect.stack()): seen.append(a)
        return real(*a, **k)
    R.gh = gh
    minutes(10)
    assert seen and not [a for a in seen if "all" in a], seen[:3]
    working("the lanes go on")
