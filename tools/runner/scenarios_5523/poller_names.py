# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5692 (24 Dec): three restart requests in 45 minutes of merges: every retired poller kept its window name until all five were taken and no pick started."""
    global CLOCK, R
    import types, sos
    st, asked, old = {}, [], []
    for m in range(0, 46):                       # new code all the time: the working poller is older than the code each time; its lanes never end
        pid = 9000 + len(asked)
        io = types.SimpleNamespace(poller=(pid, CLOCK[0] - 1, 2), code=CLOCK[0], starts=[], retired=len(old), log=lambda t: None,
                                   restart=lambda p: (asked.append(p), old.append(p)), kill=lambda p: None, runs=R.RUNS)
        sos.poller_step(CLOCK[0], io, st); CLOCK[0] += 60
    assert len(asked) == 1, f"{len(asked)} pollers were asked to go in 45 minutes"
