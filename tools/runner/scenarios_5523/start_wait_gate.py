# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6849 (31 Dec, task 6829: 14 merge starts in 7 h on one unchanged head, the gate closed): a kept gate wait is refused by every start, with no run."""
    global CLOCK, R, steady, tick, working
    steady()
    n, entered, info = 849, [], {"pr": 7, "sha": "a" * 40, "verdict": "VERDICT: PASS", "ci_red": []}
    R.process_locked = lambda issue, where: entered.append(1) or "WAITING: x"
    R.resume_lookup = lambda k: dict(info) if k == n else None
    import runner_startwait as S
    real = S.closed_task_gate, S._body, S.raise_closed_gate
    S.closed_task_gate, S._body, S.raise_closed_gate = (lambda *a: (796, False)), (lambda pr: {"body": "Refs #796"}), (lambda *a: False)
    try:
        issue = {"number": n, "labels": ["pack"], "title": "t", "body": ""}
        R.set_resume(n, "merge", "VERDICT: PASS", info["sha"])
        for _ in range(14):
            tick()
            assert R.process(issue, "remote").startswith("WAITING"), "a closed gate starts nothing"
        assert not entered, entered
    finally: S.closed_task_gate, S._body, S.raise_closed_gate = real
    working("one gated task does not stop the others")
