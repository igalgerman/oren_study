# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5736: the merge-gap step named a PR as waiting for its tester; its lane run is gone and TEST: PASS comes later on the same head: the step merges it."""
    global CLOCK, T0, W, iso, json
    import merge
    said = lambda body, t: {"body": body, "createdAt": iso(t), "author": {"login": "igalgerman"}}
    pr = {"number": 9, "headRefName": "lane/701", "headRefOid": "a" * 40, "isDraft": False, "mergeable": "MERGEABLE", "autoMergeRequest": None, "labels": [], "title": "t701", "body": "Fixes #701",
          "statusCheckRollup": [{"conclusion": "SUCCESS", "status": "COMPLETED"}], "commits": [{"committedDate": iso(T0 - 7200)}], "files": [{"path": "/".join(("oren2", "talents.js"))}],      # game-tree-ok: a path string in a fake PR, nothing is read
          "comments": [said("TEST: T2\nVERDICT: PASS", T0 - 3600)], "updatedAt": iso(T0)}
    merged, noted = [], []
    W._pl_read = lambda fields: (0, json.dumps([pr]))
    W.importlib.reload = lambda m: m
    W.merge_gap_note = lambda *a: noted.append(a)
    merge.merge_pr = lambda k: (merged.append(k), (0, f"PR #{k}: merged"))[1]
    def step(): CLOCK[0] += 300; W.mergegap_tick()
    step(); step()
    assert merged == [] and len(noted) == 1 and "tester" in noted[0][2], (merged, noted)
    pr["comments"].append(said("TEST: PASS", CLOCK[0]))
    for _ in range(8): step()      # the pass acts 30 min after the TEST: PASS
    assert merged and len(noted) == 1, (merged, noted)
