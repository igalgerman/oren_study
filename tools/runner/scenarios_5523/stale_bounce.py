def scenario():
    """#6217 (26 Dec): a finished PR was bounced for a suite name (`flow phone` read as an owner step); its body was corrected, but the resume still started a fix round on the
    old text, with nothing left to change, and the task ended blocked. The name is no owner step, and a resume on a bounce runs the pre-check again on the PR as it is now."""
    global R, T0, iso, json
    import prfake
    pr = {"body": "no link", "labels": [], "files": [], "state": "OPEN", "mergeable": "MERGEABLE", "statusCheckRollup": [{"name": "tools", "status": "COMPLETED", "conclusion": "SUCCESS"}]}
    issue = {"labels": [], "body": "## Acceptance\n- [ ] the suites `flow desktop` and `flow phone` pass\n"}
    said, read = [], prfake.gh(lambda: pr)
    def gh(*a, **k):
        if a[:2] == ("issue", "view"): return 0, json.dumps(issue)
        if a[:2] == ("pr", "comment"): said.append(a[a.index("--body") + 1]); return 0, ""
        return read(*a, **k)
    R.gh, R.wait_tools_green = gh, lambda *a, **k: "green"
    bounce = R.tests_gate(701, 9)
    assert R.precheck.is_bounce(bounce) and len(said) == 1, (bounce, said)
    info = R.pr_resume_info({"number": 9, "headRefOid": "a" * 40, "mergeable": "MERGEABLE", "commits": [{"committedDate": iso(T0 - 7200)}],
                             "comments": [{"body": said[0], "createdAt": iso(T0 - 3600), "author": {"login": "igalgerman"}}]})
    step, red = R.resume_of(info)
    assert (step, R.fix_resume(red, info)[0]) == ("fix", "review"), "the stored bounce starts no fix round by itself"
    pr["body"] = "Fixes o/r#701"      # corrected by hand: no new head
    assert R.tests_gate(701, 9) is None and len(said) == 1, said
