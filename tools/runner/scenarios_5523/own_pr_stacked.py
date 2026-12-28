# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6379 (28 Dec): the issues that PR 6362 names with Refs had stacked_on records pointing at PR 6362 itself, and the hand merge passes the PR number as text:
    the merge guard refused the PR as stacked on its own issue."""
    global R, json
    (R.RUNS / "5397").mkdir(parents=True, exist_ok=True)
    R._resume_file(5397, "stacked_on").write_text(json.dumps({"5370": {"pr": 6362, "sha": "a" * 40}}))
    guard = lambda pr: R.stack_refusal([5370, 5397], state=lambda b: "OPEN", labels=lambda b: [], merged=lambda b, v: False, pr=pr)
    assert guard(6362) == guard("6362") == "", (guard(6362), guard("6362"))
    assert "stacked on #5370" in guard("6363")
