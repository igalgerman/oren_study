# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5689: a merged file that does not import: the running watchdog keeps ticking (and beating); it used to skip every tick."""
    global W
    stamp, ticks = iter([{"a.py": 1}, {"a.py": 2}]), []
    def broken(*a, **k): raise ImportError("no module named x")
    W.stamps, W.reload_all, W.tick = lambda *a: next(stamp), broken, lambda: ticks.append(1)
    W.loop(True)
    assert ticks == [1], "the reload failed and the tick was skipped: the beat stops"
