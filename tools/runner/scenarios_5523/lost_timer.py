def scenario():
    """#5858 (24 Dec): a restart deleted the one-off timer that was to end a temporary override. Now the end time is a file: a watchdog
    that starts long after it (nothing in memory) puts the value back in the file and in its own settings, once."""
    global CLOCK, Path, R, W, WORLD, alarm_keys, sys, tempfile
    import localcfg, tomllib
    h = Path(tempfile.mkdtemp(prefix="tmpo-"))
    (h / "config.toml").write_text("budget_zero = true\n", encoding="utf-8")
    localcfg.temp_set("budget_zero", False, CLOCK[0] + 600, h, R.RUNS, now=CLOCK[0])
    W.temp_override_tick(CLOCK[0], here=h)
    assert R.CFG["budget_zero"] is False, "a new override must reach the running watchdog"
    CLOCK[0] += 7200
    W.temp_override_tick(CLOCK[0], here=h)
    assert tomllib.loads((h / "config.local.toml").read_text(encoding="utf-8")) == {} and R.CFG["budget_zero"] is True, R.CFG.get("budget_zero")
    W.temp_override_tick(CLOCK[0] + 60, here=h)
    assert len([n for n in WORLD.notes if "#5858" in n]) == 1 and not alarm_keys(), (WORLD.notes, alarm_keys())
    import inspect
    assert 'step("temp_override_tick", temp_override_tick)' in inspect.getsource(sys.modules["watchdog"].tick)
