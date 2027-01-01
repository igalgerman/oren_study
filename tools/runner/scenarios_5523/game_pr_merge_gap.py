def scenario():
    """#6801 (1 Jan): the game repo's trial PR had a PASS and green checks and was never merged: the merge-gap pass listed the factory repo only.
    One pass merges the ready PR of both repos, each in its own repo, although both have the same number."""
    global CLOCK, R, T0, W, alarm_keys, iso, steady
    import merge
    steady()
    game = "someone/the-game-under-test"
    R.repos.GAME = game
    def pr(n):
        said = {"body": "VERDICT: PASS", "createdAt": iso(T0 + 60), "author": {"login": "igalgerman"}}
        return {"number": 154, "title": "t", "body": f"Fixes {R.REPO}#{n}", "headRefOid": str(n % 10) * 40, "headRefName": f"lane/{n}", "isDraft": False,
                "mergeable": "MERGEABLE", "labels": [], "files": [{"path": "docs/a.md"}], "autoMergeRequest": None, "commits": [{"committedDate": iso(T0)}],
                "statusCheckRollup": [{"name": "ci", "status": "COMPLETED", "conclusion": "SUCCESS"}], "comments": [said], "updatedAt": iso(T0 + 60)}
    merged = []
    W._pl_read = lambda fields: (0, __import__("json").dumps([pr(701)]))
    W._snap_repo = lambda rp: [pr(702)] if rp == game else []
    R.gh = lambda *a, **k: (0, "[]") if a[:2] == ("issue", "list") else (0, "diff --git a/docs/a.md b/docs/a.md\n") if a[:2] == ("pr", "diff") else (1, "")
    merge.merge_pr = lambda n, **k: (merged.append((R.cur_repo(), n)), (0, "merged"))[1]
    CLOCK[0] += 3600; W._mergegap["last"] = 0
    W.mergegap_tick()
    assert sorted(merged) == sorted([(R.REPO, "154"), (game, "154")]), merged
    assert not alarm_keys(), alarm_keys()
