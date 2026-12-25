# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5889 (24 Dec): a lane A review worker stopped with nothing done: it joined its two reads, and the guard refused the token count the stop hook asks for."""
    global R
    import owner_order as O
    task = R.remote_worker_prompt(701, "review", labels=["owner-order", "review"])
    assert "each prescribed read as its own command, one per call" in task, task
    refused = lambda c: O.hook_refuses("Bash", {"command": c}, O.own_order(task))
    reads = ["python3 tools/runner/view.py issue 701", f"gh api repos/{R.REPO}/issues/701/comments"]
    assert not any(map(refused, reads + [O.RUN_TOKENS])), "one read per call and the token count pass"
    assert refused("; ".join(reads)) and refused(O.RUN_TOKENS + " && rm f"), "nothing joined passes"
