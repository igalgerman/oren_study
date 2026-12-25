# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5885 (24 Dec, #5857): two open PRs on one issue: the review of #5875 was refused by the runs counted on the head of #5865."""
    global R, json, os, starts
    import remote
    heads = {5865: "8" * 40, 5875: "9" * 40}
    R.gh = lambda *a, **k: (0, json.dumps({"headRefOid": heads[int(a[2])]})) if a[:2] == ("pr", "view") else (1, "")
    R.find_pr = lambda n: 5865
    starts._write(701, {"steps": {"review@" + "8" * 12: starts.STEP_MAX}}, R.RUNS)
    os.environ["OREN_TEST"] = "0"      # step_head reads no head in a test run; the reads above are stubs
    with starts.for_pr(5875): remote.launch(701, "t", ".", run=lambda c, env=None: (0, ""), name="review-701")
    assert starts._read(701, R.RUNS)["steps"].get("review@" + "9" * 12) == 1, starts._read(701, R.RUNS)
