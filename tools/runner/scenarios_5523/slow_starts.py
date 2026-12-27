# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5527 (24 Dec): on a loaded PC each pick and start took minutes, the picks together passed the 10 min pass.lock limit, so no pass finished. A pass stops
    picking in time; the next ones fill the rest."""
    global CLOCK, R, WORLD, minutes
    import passlog as PL
    PL._clock = lambda: CLOCK[0]
    took, real = [], R.run_pass
    def timed():
        t0 = CLOCK[0]; rc = real(); took.append(CLOCK[0] - t0); return rc
    R.run_pass = timed
    R.start_chosen = lambda chosen, wmap, **k: (CLOCK.__setitem__(0, CLOCK[0] + 250), WORLD.start(chosen, wmap))[1]
    minutes(5)
    assert took and max(took) < R.CFG["pass_lock_max_min"] * 60, f"a pass took {max(took or [0]):.0f} s"
    lanes = R.governor_now(CLOCK[0])["lanes"]
    assert lanes >= 3, f"the case needs more lanes than one pass can fill: {lanes}"
    assert len(WORLD.workers()) >= 3, f"the next passes fill the rest: {WORLD.workers()}, passes {took}"
