def scenario():
    """#6823 (31 Dec): new starts with P1 overtook waiting fix rounds again and again (one 13 times), so reviewed work sat while new work began. A round that has
    waited 20 minutes holds the free lane against a ready P1; a show stopper still starts."""
    global CLOCK, R, WORLD, lane_count, json
    import lane_count
    gv = {"lanes": 1, "stop": False}
    pick = lambda: [c["number"] for c, _ in R.pass_choice(list(WORLD.issues.values()), 0, 4, gv, 0, lambda n: False, where=lambda n: "remote", off=lambda n: False)]
    WORLD.issues = {n: WORLD.issues[n] for n in (701,)}          # one ready P1
    for minute in range(20):
        lane_count.mark_fix_wait(R.RUNS, 5, ["P2"], CLOCK[0])
        assert pick() == [701], f"minute {minute}: under 20 minutes a P1 goes first: {R.PICK_WHY}"
        CLOCK[0] += 60
    lane_count.mark_fix_wait(R.RUNS, 5, ["P2"], CLOCK[0])
    assert pick() == [], "the P1 overtook a fix round that waited 20 minutes"
    WORLD.issues[701]["labels"].append("P0")
    assert pick() == [701], f"a show stopper goes first: {R.PICK_WHY}"
