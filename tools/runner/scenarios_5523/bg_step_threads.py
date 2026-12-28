# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5847 (27 Dec): the watchdog held up to 16 threads (limit 12): a background step is one thread, and a hung one is still cut off by the fast pass."""
    global W, threading
    said, hang = [], threading.Event()
    W.log = said.append
    before = threading.active_count()
    for name in ("check_lanes", "health_tick", "alive_tick", "topics_tick"): W.bg_step(name, hang.wait, limit=1e-9)
    assert threading.active_count() == before + 4, threading.enumerate()
    while W.live_steps() < 4: threading.Event().wait(0.01)
    threading.Event().wait(0.1); W.start_pass_lock = lambda: None; W.FAST_STEPS = (); W.fast_pass()
    assert sorted(W._abandoned) == ["alive_tick", "check_lanes", "health_tick", "topics_tick"], (W._abandoned, said)
    hang.set(); W.join_bg(); assert W.live_steps() == 0
