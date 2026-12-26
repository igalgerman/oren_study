# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#3613 (24 Dec): Windows locks state files. owner_q's save waits out a lock past 5 tries; a lock that never goes on the inspector's read
    position does not kill its waiter, and the queued line is still handed out."""
    global R, WORLD, os
    import inspector_queue as Q, owner_q as OQ
    R.RUNS.mkdir(parents=True, exist_ok=True); real = os.replace; left = [8]
    def locked(a, b):
        if str(b).endswith(Q.POS): raise PermissionError(13, "locked")
        if str(b) == str(OQ._state_path()) and left[0] > 0: left[0] -= 1; raise PermissionError(13, "locked")
        return real(a, b)
    os.replace = locked
    try:
        OQ._save({"issue": 7, "posted": []})
        Q.read(R.RUNS); assert Q.hold("inspector", "[watchdog>inspector ALARM m1] one", R.RUNS)
        got = Q.wait(R.RUNS, timeout_s=60, sleep=lambda s: None); Q.ack(got.pos, R.RUNS)
        assert len(got) == 1 and Q.read(R.RUNS) == got, got
    finally: os.replace = real
    assert OQ._state()["issue"] == 7 and not WORLD.alarms, (OQ._state(), WORLD.alarms)
