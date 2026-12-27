# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5329 (22 Dec, task 5254): a waiting task whose head, checks and comments keep changing is entered at most twice an hour; a changed verdict enters it at once."""
    global CLOCK, R, steady, tick, working
    steady()
    n, entered, info = 706, [], {"pr": 7, "verdict": "VERDICT: PASS", "ci_red": []}
    def locked(issue, where): entered.append(CLOCK[0]); return "WAITING: x"
    R.process_locked, R.MERGE_OK = locked, lambda *a: "closed"
    R.resume_lookup = lambda k: dict(info) if k == n else None
    issue = {"number": n, "labels": ["pack"], "title": "t", "body": ""}
    for m in range(60):
        tick()
        info.update(sha=f"{m // 7:040x}", ci_open=m % 4, talk=[m // 5])
        R.process_one(issue, "remote")
    assert len(entered) == 2, entered
    info["verdict"] = "VERDICT: FAIL"; R.process_one(issue, "remote"); assert len(entered) == 3, entered
    working("one waiting task does not stop the others")
