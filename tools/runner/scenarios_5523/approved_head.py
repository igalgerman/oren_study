def scenario():
    """#5892 (24 Dec): GitHub refused the PR comments and commits in the cache refresh; the kept comments ended with the FIX of an older head, so an approved head got a
    fix round with nothing to push and ended STUCK. The cache leaves such a PR to GitHub, and the run reads the verdict of the head from GitHub before a fix round."""
    global R, T0, ghcache, iso, json
    said = lambda body, t: {"body": body, "createdAt": iso(t), "author": {"login": "igalgerman"}}
    old = said(R.precheck.verdict_text(["CI check failed: tools"]), T0 - 9000)
    pr = {"number": 9, "headRefOid": "a" * 40, "mergeable": "MERGEABLE", "updatedAt": iso(T0)}
    cached = ghcache._heal([ghcache._flat({**pr, "comments": None, "commits": None})], [{"number": 9, "updatedAt": iso(T0 - 8000), "comments": [old]}])
    assert R.resume_of(R.pr_resume_info(cached[0]))[0] == "fix", "the copy that misled the runner"
    for f in ("comments", "commits"): assert ghcache._pick(cached, ["number", f]) is None, f
    R.pr_rest.view = lambda *a, **k: (0, json.dumps({**pr, "commits": [{"committedDate": iso(T0 - 7200)}], "comments": [old, said("TEST: T0\nVERDICT: PASS", T0 - 3600)]}))
    assert R.head_pass(9) == ("a" * 40, "TEST: T0\nVERDICT: PASS")
