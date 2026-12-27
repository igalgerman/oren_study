# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6349 (27 Dec, #653): GitHub recorded no close/reopen on the rolling canary after 15 Dec, so the run before's merged PR looked new: the
    after-merge step closed the reopened canary and its worker never started."""
    global CLOCK, R, WORLD, alarm_keys, iso, json, os, minutes, steady
    import canary as C, review_log
    os.environ["HYGIENE_GROOM"] = "on"
    R.CANARY_SLOT = 1
    steady()
    merged = {"number": 88, "mergedAt": iso(CLOCK[0] - 80000), "headRefName": "lane/799"}
    with open(R.RUNS / "stats.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps({"event": "review_pass", "issue": 799, "ts": CLOCK[0] - 90000}) + "\n")
    review_log.record(88, "a" * 40, "opus", "medium", "review", "pass", R.RUNS)
    R.remote.pr_for = lambda n, run=None, state="open", repo=None, merged_since=None: (88, "lane/799") if n == 799 and state == "merged" and (not merged_since or merged["mergedAt"] >= merged_since) else (None, None)
    R.remote.find_pr_repo = lambda n, run=None, state="open", merged_since=None, **k: (merged, R.REPO) if R.remote.pr_for(n, state=state, merged_since=merged_since)[0] else (None, None)
    timeline = [{"event": "closed", "created_at": iso(CLOCK[0] - 900000)}, {"event": "reopened", "created_at": iso(CLOCK[0] - 800000)}]
    canary = {**WORLD.issues[701], "number": 799, "title": C.TITLE, "labels": C.LABELS.split(",")}
    WORLD.issues[799] = canary
    base = WORLD.gh
    R.gh = lambda *a, **k: (0, json.dumps(timeline)) if a[0] == "api" and "/issues/799/timeline" in a[1] else base(*a, **k)
    def gh(cmd, env=None):
        if cmd[:3] == ["gh", "issue", "list"]: return 0, json.dumps([{"number": 799, "title": C.TITLE, "state": "CLOSED", "labels": canary["labels"]}])
        if cmd[2] == "comment":     # GitHub records the comment, never the reopen
            timeline.append({"event": "commented", "created_at": iso(CLOCK[0]), "user": {"login": "oren-study-bot[bot]"}, "body": cmd[cmd.index("--body") + 1]})
        return 0, ""
    assert C._open(gh, {}, CLOCK[0], "test", lambda m: None), "the new run opens"
    minutes(5); assert 799 in WORLD.workers(), f"the new canary run got no worker: {WORLD.workers()}, {R.after_hold(799)}"
    assert not alarm_keys(), alarm_keys()
