def scenario():
    """#5937 (25 Dec): reviewed, green owner-merge PRs with no owner-only reason got an owner card and no approver. The merge-gap pass starts ONE approver per head."""
    global CLOCK, R, T0, W, alarm_keys, iso, steady
    import mergegap, review_log
    steady()
    head, started, cards = "a" * 40, [], []
    R._approver_files = lambda pr, log=None: ([{"path": "tools/runner/stats.py", "status": "modified"}], {})
    R._approver_files_read = lambda pr, log=None: (*R._approver_files(pr), "ok")
    R.remote.start = lambda *a, **k: started.append(k.get("name")) or {"ok": True}
    review_log.record(31, head, "opus", "medium", "review", "pass", R.RUNS)
    pr = {"number": 31, "title": "t", "body": "Fixes #701", "headRefOid": head, "headRefName": "lane/701", "isDraft": False, "mergeable": "MERGEABLE",
          "labels": [{"name": "owner-merge"}], "files": [{"path": "tools/runner/stats.py"}], "autoMergeRequest": None,
          "statusCheckRollup": [{"name": "tools", "status": "COMPLETED", "conclusion": "SUCCESS"}], "commits": [{"committedDate": iso(T0)}],
          "comments": [{"body": "VERDICT: PASS", "createdAt": iso(T0 + 60), "author": {"login": "igalgerman"}}]}
    for _ in range(3):
        CLOCK[0] += 300
        mergegap.tick(R.gh, lambda k: (1, "PR has label owner-merge"), W.merge_gap_note, R.RUNS / "mergegap.json", now=CLOCK[0], read_prs=lambda: [pr],
                      card=cards.append, gate=lambda r: "closed", declined=lambda r: "")
    assert started == ["approver-31"] and cards == [], (started, cards)
    assert not alarm_keys(), alarm_keys()
