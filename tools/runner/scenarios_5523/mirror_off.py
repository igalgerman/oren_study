def scenario():
    """#6495 (24-29 Dec): the factory moved to a machine whose config had no `game_checkout`; the mirror step returned without a word and the game repo stayed behind for days."""
    global CLOCK, R, W, WORLD
    state = ["OPEN"]
    R.issue_state_live = lambda n: state[0] if n == 796 else ""
    R.CFG = {k: v for k, v in R.CFG.items() if k != "game_checkout"}
    said = lambda: [(r, t) for r, _, t in WORLD.alarms if r == "MIRROR-OFF"]
    W.mirror_tick()
    assert len(said()) == 1 and "game_checkout is not set" in said()[0][1] and "796_game_checkout.py" in said()[0][1], WORLD.alarms
    W.mirror_tick()
    assert len(said()) == 1, "checked at most every 10 min"
    state[0] = "CLOSED"; CLOCK[0] += 3600; W.mirror_tick()
    assert len(said()) == 1, "#796 closed: no alarm"
    state[0] = ""; CLOCK[0] += 3600; W.mirror_tick()
    assert len(said()) == 2, "an unreadable issue state does not silence it"
    import mirror
    mirror.stop(); state[0] = "OPEN"; CLOCK[0] += 3600; W.mirror_tick()
    assert len(said()) == 2, "stopped with --stop: no alarm"
