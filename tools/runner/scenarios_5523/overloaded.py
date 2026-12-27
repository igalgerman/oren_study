# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5847 (24 Dec): 1.67 GB and 33 threads: hung steps do not pile up, and a watchdog over its memory limit restarts with exactly one alarm."""
    global W, threading
    import procs
    exits, hang, raised = [], threading.Event(), []
    W._exit, procs.rss_mb = exits.append, lambda pid=None: 1670
    W.alarm = lambda rule, subject, text, **k: raised.append(rule)
    for i in range(12): W.step(f"hang{i}", lambda: threading.Event().wait() if hang.is_set() else hang.wait(), limit=0.05)
    assert W.live_steps() == W.MAX_LIVE_STEPS, W.live_steps()
    beats = []; W.bg_step("health_tick", beats.append, 1); W.join_bg(); assert beats == [1]      # #6045 (25 Dec): the health job ran on, no HEALTH JOB SILENT
    W.memory_tick(); assert exits == []
    W.memory_tick(); assert exits == [3] and raised == ["OVERLOAD"], (exits, raised)
    hang.set()
