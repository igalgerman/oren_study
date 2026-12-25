# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5562 (23 Dec, task 5475): review PASS, the run waited for the merge-OK, the PR was merged outside any run: the next pass runs the after-merge step
    (live check, close); no worker is started, no lane taken, no model start counted."""
    global CLOCK, R, WORLD, alarm_keys, iso, json, minutes
    import review_log
    for n in (702, 703, 704, 705, 706): WORLD.finish(n)
    closed, gh0 = [], WORLD.gh
    def gh(*a, **k):
        if a[:2] == ("issue", "view") and int(a[2]) in WORLD.issues:
            return 0, json.dumps({"labels": [{"name": l} for l in WORLD.issues[int(a[2])]["labels"]], "comments": [], "state": "OPEN"})
        if a[:2] == ("issue", "close"): closed.append(int(a[2])); WORLD.issues.pop(int(a[2]), None)
        return gh0(*a, **k)
    R.gh = gh
    merged = {"number": 88, "mergedAt": iso(CLOCK[0] - 600)}
    R.remote.pr_for = lambda n, *a, **k: (None, None)
    R.remote.find_pr_repo = lambda n, *a, **k: (merged, R.REPO) if n == 701 else (None, None)
    R.reopened_at = lambda *a, **k: ""
    R.merged_is_game, R.merged_proof = (lambda n: False), (lambda n: "")
    R.pr_live_check = lambda n: (True, "LIVE: LIVE-CHECK ok on main")
    R.live_proof_retry = lambda: (None, "")
    R.RUNS.mkdir(parents=True, exist_ok=True)
    (R.RUNS / "stats.jsonl").write_text(json.dumps({"event": "review_pass", "issue": 701, "ts": CLOCK[0] - 3600}) + "\n", encoding="utf-8")
    review_log.record(88, "a" * 40, "opus", "medium", "review", "pass", R.RUNS)
    minutes(5)
    assert not (R.RUNS / "701").exists() or not (R.RUNS / "701" / "worker1.out").exists(), "a worker was started for merged work"
    assert not WORLD.workers(), WORLD.workers()
    assert closed == [701], f"the after-merge step did not close it: {closed}; {alarm_keys()} {WORLD.notes}"
    assert not R.starts.count(701)
