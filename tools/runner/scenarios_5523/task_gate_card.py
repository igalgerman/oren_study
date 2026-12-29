# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, alarm_keys, ...).
def scenario():
    """#6529 (29 Dec, PR 6499): the task said the PR merges only with the owner's recorded answer, its files were not on his fixed list and the review ended PURPLE hold: his yes on the
    review question opened nothing and no merge card came. The watchdog's sweep asks ONE merge card for the head, and never starts an approver for it."""
    global R, W, os, json, alarm_keys
    import merge_ok as M, owner_q as OQ
    head, me, asked = "a" * 40, {"login": "igalgerman"}, []
    issue = {"number": 701, "labels": [{"name": "blocked"}], "body": "It merges only with the owner's own recorded answer on its card.", "state": "open"}
    pr = {"number": 7, "title": "t", "labels": [], "isDraft": False, "mergeable": "MERGEABLE", "state": "OPEN", "headRefOid": head, "baseRefName": "main", "body": "Fixes #701",
          "statusCheckRollup": [{"name": "tests", "status": "COMPLETED", "conclusion": "SUCCESS"}], "files": [{"path": "tools/runner/merge.py"}],
          "commits": [{"oid": head, "committedDate": "2026-12-22T16:00:00Z"}], "comments": [{"body": "VERDICT: PURPLE האם למזג את PR #7? hold", "createdAt": "2026-12-22T17:00:00Z", "author": me}]}
    R.gh = lambda *a, **k: (0, json.dumps([issue] if a[:2] == ("issue", "list") else issue if a[0] == "issue" else pr))
    W._pl_read = lambda *a, **k: (0, json.dumps([pr]))
    W._gh_read = lambda *a, **k: R.gh(*a)
    R._approver_files_read = lambda *a, **k: ([{"path": "tools/runner/merge.py", "previous": "", "status": "modified"}], {}, "ok")
    R.APPROVER_ASK = lambda *a, **k: (_ for _ in ()).throw(AssertionError("an approver was asked"))
    M.auto_carry_live = lambda *a: False
    OQ.question_comments = lambda *a, **k: []; OQ.gate_read = lambda *a, **k: ([], [])
    OQ.post = lambda w, text, *a, **k: asked.append((M.mark_of(text), k.get("gates"))) or "url"
    os.environ.pop("OREN_TEST")      # the tick does nothing under a test; every read and write of it is a fake here
    try:
        W.merge_ok_sweep_tick(); W._sweep_last[0] = 0; W.merge_ok_sweep_tick()
    finally: os.environ["OREN_TEST"] = "1"
    assert asked == [((7, head), (701,))] and not alarm_keys(), (asked, alarm_keys())
