def scenario():
    """#5314 (22 and 24 Dec, canary #653): the sweep in GitHub Actions has no review log, called every arming "not an Opus review" and took it off: green reviewed PRs waited for a hand merge."""
    global MG, R, T0, iso, json
    import merge as MG
    log = R.RUNS / "review_log.jsonl"; assert not log.exists()
    head, off = "a" * 40, []
    pr = {"number": 7, "state": "OPEN", "isDraft": False, "labels": [], "headRefOid": head, "headRefName": "lane/701", "body": "Fixes #701", "mergeable": "MERGEABLE", "files": [{"path": "tools/x.py"}],
          "commits": [{"committedDate": "2026-12-01T00:00:00Z"}], "autoMergeRequest": {"enabledAt": iso(T0), "enabledBy": {"login": "app/oren-study-bot"}}, "statusCheckRollup": [{"name": "tests", "workflowName": "tests", "conclusion": "", "status": "IN_PROGRESS"}],
          "comments": [{"body": "ok\nTEST: T0\nVERDICT: PASS", "createdAt": "2026-12-02T00:00:00Z", "author": {"login": "igalgerman"}}]}
    def gh(*a, **k):
        if "--disable-auto" in a: off.append(a)
        if a[:2] == ("pr", "list"): return 0, json.dumps([{"number": 7}])
        if a[:2] == ("pr", "view"): return 0, json.dumps(pr)
        return 0, "diff --git a/tools/x.py b/tools/x.py\n+x = 1\n" if a[:2] == ("pr", "diff") else ""
    R.gh, R.GATE, R.MERGE_OK, R.ISSUE_LABELS = gh, lambda n: "none", lambda *a: "closed", lambda n, log=None: []
    R.HIS_REASON = lambda pr, log=None: ""      # #6493: the file read of the owner rule
    rc, lines = MG.sweep_armed(); assert rc == 0 and off and "#5651" in lines[0] and "Opus" not in lines[0], f"#5651: disarmed for the main CI rule, not for the missing log: {lines}"
    assert "Opus" in R.merge_block(7, sha=head), "the merge itself still needs the Opus review"
    off.clear(); pr["comments"] = []; rc, lines = MG.sweep_armed(); assert off and "#5651" not in lines[0], f"no review PASS on the head: disarmed for that reason, log or no log: {lines}"
