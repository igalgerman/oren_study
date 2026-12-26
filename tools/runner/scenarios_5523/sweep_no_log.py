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
    R.gh, R.GATE, R.MERGE_OK, R.ISSUE_LABELS, R.merge_rules_where_pc = gh, lambda n: "none", lambda *a: "closed", lambda n, log=None: [], lambda: True
    got = MG.sweep_armed(); assert got == (0, []) and not off, f"the sweep took off an arming it cannot judge: {got}"
    assert "Opus" in R.merge_block(7, sha=head), "the merge itself still needs the Opus review"
    pr["comments"] = []; MG.sweep_armed(); assert off, "no review PASS on the head: disarmed, log or no log"
