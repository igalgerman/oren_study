# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5597 (23-24 Dec): the owner's server move did not finish overnight: move tasks kept waiting on each other's files and nothing alarmed. A waiting owner
    order keeps its files (no other task takes one), and past the ETA given to him the orchestrator and he hear it once."""
    global CLOCK, R, W, WORLD, minutes
    import eta, owner_push
    def task(n, files, *labels): WORLD.issues[n] = {**WORLD.issues[706], "number": n, "labels": ["ready-for-agent", "pack", *labels],
                                                    "body": f"edit {files}\n\n## Acceptance\n- [ ] `x` ends with y\n"}
    WORLD.issues = {706: {"number": 706, "labels": [], "title": "t", "body": "", "createdAt": "2026-12-01T00:00:00Z", "author": {"login": "igalgerman"}}}
    task(701, "tools/a.py"); task(702, "tools/a.py and tools/b.py", "owner-order"); task(703, "tools/b.py", "P0"); del WORLD.issues[706]
    WORLD.add_run(701)
    eta.log_eta({"issue": 702, "ts": CLOCK[0] + 1800, "ahead": 0, "chain": 0}, CLOCK[0], R.RUNS / "eta.jsonl")
    told, notes = [], []
    W._send_to, owner_push.send = lambda who, text: told.append(text), lambda text, **k: notes.append(text) or 1
    minutes(40)
    assert WORLD.workers() == [701], f"703 took a file the waiting order needs: {WORLD.workers()}"
    for _ in range(3): W.owner_order_tick()
    assert len([t for t in told if "ETA" in t and "#702" in t]) == 1 and len(notes) == 1 and "#702" in notes[0], (told, notes)
    WORLD.finish(701); minutes(5)
    assert WORLD.workers() == [702], f"the order starts first: {WORLD.workers()}"
