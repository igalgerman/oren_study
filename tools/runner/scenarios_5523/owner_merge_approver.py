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
    # #6000: PR 5620, held only by the word credit_ in a test file's NAME: the approver too. #5299: the billing code next to it too; secret-looking text in it: the owner's card, no approver
    test, line = "tools/runner/test_credit_review.py", "@@ -1 +1 @@\n-assert a\n+assert b\n"
    leak = '@@ -1 +1 @@\n-a = 1\n+API_TOKEN = "example123"\n'
    for n, paths, patch, want in ((32, [test], line, (["approver-32"], [])), (33, [test, "tools/runner/credit_review.py"], line, (["approver-33"], [])),
                                  (34, [test, "tools/runner/credit_review.py"], leak, ([], [34]))):
        started.clear(); cards.clear(); head = str(n) * 20; pr.update(number=n, headRefOid=head, files=[{"path": p} for p in paths])
        R._approver_files = lambda pr, log=None: ([{"path": p, "status": "modified"} for p in paths], {p: patch for p in paths})
        review_log.record(n, head, "opus", "medium", "review", "pass", R.RUNS); CLOCK[0] += 300
        mergegap.tick(R.gh, lambda k: (1, "PR has label owner-merge"), W.merge_gap_note, R.RUNS / "mergegap.json", now=CLOCK[0], read_prs=lambda: [pr],
                      card=cards.append, gate=lambda r: "closed", declined=lambda r: "")
        assert (started, [c["pr"] for c in cards]) == want, (n, started, cards)
    assert not alarm_keys(), alarm_keys()
