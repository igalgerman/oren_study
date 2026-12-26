# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5698 (24 Dec): after the server move the play-log steps were skipped there and the play-data timers were never set up: the jobs ran nowhere, nobody was told."""
    global CLOCK, R, W, alarm_keys
    import private_jobs
    R.CFG["this_machine"] = "server"
    private_jobs.timers_on = lambda run=None: False      # only systemd is fake
    private_jobs.saves_ready = lambda *args: True        # the separate saves timer is healthy
    private_jobs.time.time = lambda: CLOCK[0]
    for _ in range(3): W.step("play_jobs_tick", W.play_jobs_tick); CLOCK[0] += 3600
    assert set(alarm_keys()) == {"PLAY-JOBS-OFF play-data"}, alarm_keys()
