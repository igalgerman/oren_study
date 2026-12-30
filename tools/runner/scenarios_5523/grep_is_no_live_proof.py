# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6628 (29 Dec, task 6441): the merged PR named `LIVE-PROOF:` points and a `LIVE-CHECK: grep ...` line; the grep passed and closed the task,
    though the job on the server still failed. The after-merge step must leave it open and say that it is on main, not yet proven live."""
    global CLOCK, R, WORLD, iso, json, minutes
    import review_log
    for n in (702, 703, 704, 705, 706): WORLD.finish(n)
    closed, said, gh0, run0 = [], [], WORLD.gh, R.run
    def gh(*a, **k):
        if a[:2] == ("issue", "view") and int(a[2]) in WORLD.issues:
            return 0, json.dumps({"labels": [{"name": l} for l in WORLD.issues[int(a[2])]["labels"]], "comments": [], "state": "OPEN", "body": ""})
        if a[:2] == ("issue", "close"): closed.append(int(a[2])); WORLD.issues.pop(int(a[2]), None)
        if a[:2] == ("issue", "comment"): said.append(a[-1])
        return gh0(*a, **k)
    def run(a, *args, **k):
        if a[:2] == ["git", "rev-parse"]: return 0, "b" * 40
        if a[:2] == ["git", "cat-file"]: return 0, k["input"].strip() + " commit"
        if a[:2] == ["git", "merge-base"] or a[0].endswith(("grep", "grep.exe")): return 0, ""
        return run0(a, *args, **k)
    R.gh, R.run = gh, run
    merged = {"number": 88, "mergedAt": iso(CLOCK[0] - 600)}
    R.remote.pr_for = lambda n, *a, **k: (None, None)
    R.remote.find_pr_repo = lambda n, *a, **k: (merged, R.REPO) if n == 701 else (None, None)
    R.remote.find_pr = lambda n, *a, **k: {"number": 88, "author": {"login": R.trust.OWNER}, "mergeCommit": {"oid": "c" * 40},
        "body": "LIVE-PROOF: point 1 on the real server.\n\nLIVE-CHECK: grep -n TAILSCALED tools/move/selfcheck.py"}
    R.reopened_at = lambda *a, **k: ""
    R.merged_is_game, R.merged_proof = (lambda n: False), (lambda n: "")
    R.RUNS.mkdir(parents=True, exist_ok=True)
    (R.RUNS / "stats.jsonl").write_text(json.dumps({"event": "review_pass", "issue": 701, "ts": CLOCK[0] - 3600}) + "\n", encoding="utf-8")
    review_log.record(88, "a" * 40, "opus", "medium", "review", "pass", R.RUNS)
    minutes(5)
    assert not closed, f"a grep closed a task with a live point: {closed}"
    assert any("on main, not yet proven live" in s for s in said), said
    assert not WORLD.workers(), WORLD.workers()
