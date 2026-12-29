# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5719 (27 Dec): a head only the runner's scripts made after a PASS got a second full review. With the push recorded no model starts;
    the same head with no record, and a head with a model's change on top, are reviewed."""
    global R
    import review_cut, review_log, script_heads
    A, B, C = "a" * 40, "b" * 40, "c" * 40
    git = lambda a: (1, "")      # nothing readable: only the record can say who made a head
    why = lambda pr, head: review_cut.skip_head(pr, head, R.RUNS, R.CFG, lambda: git, "origin/main")
    review_log.record(7190, A, "opus", "high", "review", "pass", R.RUNS)
    assert why(7190, B) == "", "no record: reviewed"
    script_heads.note(A, B, "main", runs=R.RUNS)
    assert why(7190, C) == "", "a change nobody recorded on top of it: reviewed"
    assert why(7190, B) == "main-merge" and review_log.opus_pass(7190, B, R.RUNS), "the PASS stays"
