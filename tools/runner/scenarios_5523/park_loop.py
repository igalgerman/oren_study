# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5575 (23 Dec): the day limit refuses the fix round of a task whose PR keeps going into conflict: it is parked ONCE, no pass releases it for a resolve step
    (7 parks of one task in 6 h, then a false STUCK), and the other work goes on."""
    global R, minutes, starts, steady, working
    steady()
    n, parks = 799, []
    starts.ON_DAY = lambda k, lim: parks.append(k)
    starts._day_add(n, starts.day_limit())
    for _ in range(6):
        try: starts.take(n, f"remote-{n}"); raise AssertionError("the fix start was not refused")
        except starts.LimitHit: pass
        info = {"pr": 7, "sha": "ab" * 20, "mergeable": "CONFLICTING", "verdict": "VERDICT: FIX\n1. x (a.py:1)", "lane": n}
        out = R.auto_resume([{"number": n, "labels": ["blocked", "manual"]}], lambda _: info, lambda *a, **k: None, lambda *a: None, lambda *a: None)
        assert not out, f"released again: {out}"
        minutes(5)
    assert parks == [n], parks
    working("one parked task does not stop the others")
