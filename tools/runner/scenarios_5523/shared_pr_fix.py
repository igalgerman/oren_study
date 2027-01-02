# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5913 (25 Dec): one PR fixed six issues; each got its own fix run on the one branch and they stalled, STUCK after 60 silent minutes."""
    global R, CLOCK, T0
    head, started = ["a" * 40], []
    R.head_oid = R.head_oid_live = lambda pr: head[0]
    R.pr_is_open = lambda pr: True
    R.kick_pass = lambda: None
    locks = {n: R.fix_lock(n, 850, f"run-{n}") for n in (701, 702, 703)}
    for n, (take, _release, started_mark, _holder_running) in locks.items():
        if take()[0]: started_mark(); started.append(n)
    assert started == [701], started
    def holder_pushes(s):
        head[0] = "b" * 40
        locks[701][1]()
        CLOCK[0] += s
        assert CLOCK[0] < T0 + 3600, "the waiter never woke"
    assert [R.shared_fix_wait(n, 850, sleep=holder_pushes) for n in (702, 703)] == [True, False]
