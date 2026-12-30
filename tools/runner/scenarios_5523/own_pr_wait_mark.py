# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5314 (26 Dec, canary #653, PR 6259): its run ended while the tests ran, so the task got the wait mark `blocked` + `auto-wait` for its own PR. Tests green, review PASS: the mark
    never ended (the cached look answered for the live one) and the merge step took it for a hold, so nobody merged. Each of the two is enough to get the PR merged in the canary's 20 min."""
    global CLOCK, R, T0, W, iso, REAL_WAITS, json, Path
    import merge
    n, sha, live, merged = 702, "a" * 40, [False], []
    task = {"number": n, "state": "OPEN", "labels": ["ready-for-agent", "pack", "canary"], "body": "## Acceptance\n- [ ] x", "comments": []}
    checks = lambda status, end: [{"name": "tools", "workflowName": "tests", "status": status, "conclusion": end}]
    pr = {"number": 9, "state": "OPEN", "headRefName": f"lane/{n}", "headRefOid": sha, "isDraft": False, "mergeable": "MERGEABLE", "autoMergeRequest": None, "labels": [], "title": "canary",
          "body": f"Fixes #{n}", "statusCheckRollup": checks("IN_PROGRESS", ""), "commits": [{"committedDate": iso(T0 - 600)}], "files": [{"path": "tools/runner/.canary.md"}], "comments": [], "updatedAt": iso(T0)}
    def gh(*a, **k):
        if a[:2] == ("issue", "list"): return 0, json.dumps([{"number": n, "labels": [{"name": l} for l in task["labels"]]}])
        if a[:2] == ("pr", "diff"): return 0, "diff --git a/tools/runner/.canary.md b/tools/runner/.canary.md\n+canary\n"
        if a[:2] == ("issue", "edit"):
            for flag, val in zip(a[3::2], a[4::2]):
                if flag == "--add-label": task["labels"].append(val)
                elif flag == "--remove-label": task["labels"].remove(val)
                else: task["body"] = Path(val).read_text(encoding="utf-8")
        return 0, ""
    R.gh, R.head_oid_live = gh, lambda p: sha
    R.pr_waits, R.held_refuse = REAL_WAITS
    R.resume_lookup = lambda k: R.pr_resume_info(pr) if live[0] and k == n else None
    R.pr_rest.view = lambda p, repo, fields, *a, **k: (0, json.dumps({f: pr[f] for f in fields}))
    W._pl_read = lambda fields: (0, json.dumps([pr]))
    W.importlib.reload = lambda m: m
    merge.merge_pr = lambda k: (merged.append(CLOCK[0]), (0, f"PR #{k}: merged"))[1]
    def go(mins):
        for _ in range(mins):
            CLOCK[0] += 60
            W.auto_wait_pass({"open": [json.loads(json.dumps(task))], "prs": [{**pr, "comments_cut": True}]}, lambda k: task, lambda t: None)      # GitHub refused the comments of the cached list
            W.mergegap_tick()
    held = {"auto-wait"}      # #6594: its own PR is no other task: no `blocked`
    R.tests_wait(n, "pack", R.TestsPending("pending", 9), None)
    go(9); assert held <= set(task["labels"]) and "its open PR" in task["body"], task
    pr["statusCheckRollup"] = checks("COMPLETED", "SUCCESS"); passed = CLOCK[0]
    pr["comments"] = [{"body": "TEST: T0\nVERDICT: PASS", "createdAt": iso(passed), "author": {"login": "igalgerman"}}]
    go(20); assert held <= set(task["labels"]) and merged and merged[0] - passed <= 20 * 60, f"marked for its own PR, reviewed and green, not merged in 20 min: {merged}"
    live[0] = True      # the live look at the PR works again: the mark ends and the lane can take the task
    go(7); assert not held & set(task["labels"]) and "ready-for-agent" in task["labels"] and "Waits for" not in task["body"], task
