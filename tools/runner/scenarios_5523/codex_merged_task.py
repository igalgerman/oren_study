# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6583 (29 Dec): Codex started again on 5 tasks whose PR was merged: a Codex PR logs no `review_pass`, so nothing held the task and nothing closed it.
    The state of #6523: Codex's approval record, ready-for-agent, its own `Refs` PR merged. No worker starts; the game's production check closes it."""
    global CLOCK, R, WORLD, alarm_keys, iso, json, minutes
    for n in (702, 703, 704, 705, 706): WORLD.finish(n)
    closed, gh0 = [], WORLD.gh
    def gh(*a, **k):
        if a[:2] == ("issue", "view") and int(a[2]) in WORLD.issues:
            return 0, json.dumps({"labels": [{"name": l} for l in WORLD.issues[int(a[2])]["labels"]], "comments": [], "state": "OPEN"})
        if a[:2] == ("issue", "close"): closed.append((int(a[2]), a[-1])); WORLD.issues.pop(int(a[2]), None)
        return gh0(*a, **k)
    R.gh = gh
    merged = {"number": 88, "mergedAt": iso(CLOCK[0] - 600), "headRefName": "lane/701"}
    R.remote.pr_for = lambda n, *a, **k: (None, None)
    R.remote.find_pr_repo = lambda n, *a, **k: (merged, R.REPO) if n == 701 else (None, None)
    R.reopened_at = lambda *a, **k: ""
    R.merged_is_game, R.merged_proof = (lambda n: True), (lambda n: "")
    R.live_proof_retry = lambda: (True, "LIVE: production smoke ok")
    (R.RUNS / "codex").mkdir(parents=True, exist_ok=True)
    (R.RUNS / "codex" / "approved-701.json").write_text('{"issue": 701}', encoding="utf-8")
    minutes(5)
    assert not (R.RUNS / "701" / "worker1.out").exists() and not WORLD.workers(), f"a new build started on a merged task: {WORLD.workers()}"
    assert [n for n, _ in closed] == [701] and "production smoke ok" in closed[0][1], f"not proven and closed: {closed}; {alarm_keys()} {WORLD.notes}"
    assert not R.starts.count(701)
