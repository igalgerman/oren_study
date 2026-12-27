# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6359: the rolling issue timeline omits both the reopen and the new run comment."""
    global CLOCK, R, WORLD, alarm_keys, iso, json, os, minutes, steady
    import canary as C, review_log
    os.environ["HYGIENE_GROOM"] = "on"
    R.CANARY_SLOT = 1
    steady()
    merged = {"number": 88, "mergedAt": iso(CLOCK[0] - 80000), "headRefName": "lane/799"}
    with open(R.RUNS / "stats.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps({"event": "review_pass", "issue": 799, "ts": CLOCK[0] - 90000}) + "\n")
    review_log.record(88, "a" * 40, "opus", "medium", "review", "pass", R.RUNS)
    def find_pr(n, run=None, state="open", merged_since=None, **kwargs):
        if n == 799 and state == "merged" and (not merged_since or merged["mergedAt"] >= merged_since):
            return merged, R.REPO
        return None, None

    R.remote.find_pr_repo = find_pr
    R.remote.pr_for = lambda *a, **k: (p["number"], p["headRefName"]) if (p := find_pr(*a, **k)[0]) else (None, None)
    timeline = [{"event": "closed", "created_at": iso(CLOCK[0] - 900000)}, {"event": "reopened", "created_at": iso(CLOCK[0] - 800000)}]
    canary = {**WORLD.issues[701], "number": 799, "title": C.TITLE, "labels": C.LABELS.split(",")}
    WORLD.issues[799] = canary
    base = WORLD.gh
    R.gh = lambda *a, **k: (0, json.dumps(timeline)) if a[0] == "api" and "/issues/799/timeline" in a[1] else base(*a, **k)
    comments = []
    def gh(cmd, env=None):
        if cmd[:3] == ["gh", "issue", "list"]: return 0, json.dumps([{"number": 799, "title": C.TITLE, "state": "CLOSED", "labels": canary["labels"]}])
        if cmd[2] == "comment":
            comments.append(cmd[cmd.index("--body") + 1])
        return 0, ""
    assert C._open(gh, {}, CLOCK[0], "test", lambda m: None), "the new run opens"
    assert len(comments) == 1 and comments[0].startswith(R.CANARY_RUN)
    assert not R.after_pending([canary]), f"the runner wants to finish the previous canary PR: {R.after_hold(799)}"
    minutes(5)
    assert 799 in WORLD.workers(), f"the new canary run got no worker: {WORLD.workers()}, {R.after_hold(799)}"
    assert not alarm_keys(), alarm_keys()

    merged.update(number=89, mergedAt=iso(CLOCK[0]))
    review_log.record(89, "b" * 40, "opus", "medium", "review", "pass", R.RUNS)
    R.AFTER_SEEN.clear()
    assert "#89" in R.after_hold(799), "the current run's merge still gets its after-merge hold"
