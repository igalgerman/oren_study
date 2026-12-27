# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#4587 (24 Dec): a run is gone, its issue stays in-progress with an open PR, and GitHub reads are slow: orphan_tick reads that one PR, not every open PR
    (it read them all on the main loop and hit its 240 s limit)."""
    global CLOCK, R, W, WORLD, ghcache, iso, json
    def pr(n): return {"number": n, "title": "t", "labels": [], "state": "OPEN", "isDraft": False, "mergeable": "CONFLICTING", "updatedAt": iso(CLOCK[0]), "createdAt": iso(CLOCK[0]),
                       "headRefName": f"lane/{n}", "headRefOid": f"sha{n}", "body": f"Fixes #{n}", "commits": [], "comments": []}
    prs = [pr(n) for n in (701, *range(801, 830))]
    WORLD.issues[701]["labels"] = ["in-progress", "pack"]
    ghcache._save({"ts": CLOCK[0], "open": WORLD.open(), "open_complete": True, "closed": [], "prs": prs, "prs_complete": True, "open_prs": len(prs), "game": {}})
    (R.RUNS / "701").mkdir(parents=True, exist_ok=True); (R.RUNS / "701" / "where").write_text("remote")
    def slow(cmd, *a, **k):
        c = [str(x) for x in cmd]
        if c[:1] != ["gh"]: return 1, ""
        CLOCK[0] += 5
        if c[1:3] == ["pr", "view"]: return 0, json.dumps(pr(int(c[3])))
        return 1, "refused (test)"
    R.run, R.repos.GAME = slow, None
    t0 = CLOCK[0]; W.orphan_tick([])
    assert "701" in json.loads((R.RUNS / "orphans_seen.json").read_text(encoding="utf-8")), "the orphan is found"
    assert CLOCK[0] - t0 <= 60, f"orphan_tick took {CLOCK[0] - t0:.0f} s of GitHub reads"
