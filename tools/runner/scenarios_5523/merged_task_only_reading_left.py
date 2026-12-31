# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6780 (live case #6670): PR merged, the after-merge step ran, only a one-day reading left: no worker until its live check fails."""
    global CLOCK, R, WORLD, iso, json, minutes, steady
    steady()
    merged = {"number": 88, "mergedAt": iso(CLOCK[0] - 80000), "headRefName": "lane/799"}
    R.remote.find_pr_repo = lambda n, run=None, state="open", merged_since=None, **k: (
        (merged, R.REPO) if n == 799 and state == "merged" and (not merged_since or merged["mergedAt"] >= merged_since) else (None, None))
    R.remote.pr_for = lambda *a, **k: (None, None)
    R.reopened_at = lambda n, min_closed=3600, strict=False: ""
    (R.RUNS / "799").mkdir(exist_ok=True)
    (R.RUNS / "799" / "after_merge").write_text(iso(CLOCK[0] - 70000), encoding="utf-8")
    with open(R.RUNS / "stats.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps({"event": "review_pass", "issue": 799, "ts": CLOCK[0] - 90000}) + "\n")
    import review_log
    review_log.record(88, "a" * 40, "opus", "medium", "review", "pass", R.RUNS)
    body = "## Acceptance\n- [ ] LIVE-PROOF: the server check is quiet for one day\n"
    task = {**WORLD.issues[701], "number": 799, "body": body, "labels": ["ready-for-agent", "pack", "P1"]}
    WORLD.issues[799] = task
    base, said = WORLD.gh, []
    R.gh = lambda *a, **k: (0, json.dumps({"body": body, "comments": said, "labels": [{"name": l} for l in task["labels"]]})) if a[:3] == ("issue", "view", "799") else base(*a, **k)
    started = lambda: [e for e in map(json.loads, (R.RUNS / "stats.jsonl").read_text(encoding="utf-8").splitlines()) if e["event"] == "start" and e["issue"] == 799]
    for n in (704, 705, 706): del WORLD.issues[n]      # 799 is the only work left for the free lane
    WORLD.finish(701)
    minutes(10)
    assert not started(), "a worker with nothing to build"
    said.append({"body": "LIVE-CHECK failed (2026-12-30): `grep x y` exit 1", "createdAt": iso(CLOCK[0]), "author": {"login": R.trust.OWNER}})
    R.AFTER_SEEN.clear()
    minutes(10)
    assert started(), f"a failed live check goes back to a worker: {R.after_hold(799, body=body)}"
