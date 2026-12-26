# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5578 (23 Dec): one PR got four full reviews, another three PASS reviews on one head in 12 minutes. A lane run, its resume, the gap review and a hand start
    on one diff: one starts; after its PASS none does."""
    global R
    import review_log
    R.pr_diff = lambda pr: "diff --git a/f b/f\n@@ -1 +1 @@\n+x\n"; R.head_oid_live = lambda pr: "a" * 40
    starters = ("run-701", "run-701", "gap", "hand")
    got = [R.review_start(701, 7010, "a" * 40, who)[0] for who in starters]
    assert got == ["go", "held", "held", "held"], got
    review_log.record(7010, "a" * 40, "opus", "high", "review", "pass", R.RUNS)
    got = [R.review_start(701, 7010, "a" * 40, who)[0] for who in starters]
    assert got == ["pass"] * 4, got
