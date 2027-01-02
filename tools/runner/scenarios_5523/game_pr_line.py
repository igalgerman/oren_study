def scenario():
    """#6813 (30 Dec): a green, reviewed game PR waited over 4 hours: the small groups of #6540 never take a PR with game files and kept main busy before it.
    Now the merge step of each ready PR asks the group first: two game PRs are tested together once and merge together, and no branch is updated for it."""
    global R, json
    import base64, re
    from unittest.mock import patch
    import merge as MG, merge_group

    heads, files = {"1": "a" * 40, "2": "b" * 40}, {"1": ["oren2/talents.js"], "2": ["oren2/arcade.js"]}      # game-tree-ok: only path names
    commits = [("0" * 40, "")]      # main, oldest first: (sha, parent)
    merged, branches, clock = [], [], [1_800_000_000.0]
    tree = lambda count: f"tree-{count}"
    flow = base64.b64encode(b"branches: [main, 'merge-group/**'] Merge-group: ").decode()

    def gh(*args, **kwargs):
        if args[:2] == ("pr", "view"):
            return 0, json.dumps({"headRefOid": heads[args[2]], "state": "MERGED" if args[2] in merged else "OPEN", "body": "", "labels": [],
                                  "statusCheckRollup": [{"name": "tests", "conclusion": "SUCCESS", "status": "COMPLETED"}]})
        if args[:2] == ("pr", "merge") and "--squash" in args:
            merged.append(args[2]); commits.append((f"{len(merged):040d}", commits[-1][0])); return 0, ""
        if args[0] != "api": return 0, ""
        path = next(a for a in args if a.startswith("repos/"))
        if "DELETE" in args: return 0, ""
        if path.endswith("git/refs"): branches.append(next(a for a in args if a.startswith("ref="))); return 0, "{}"
        if path.endswith("/merges"):
            count = 1 if f"head={heads['1']}" in args else 2
            return 0, json.dumps({"sha": f"{count}c" * 20, "commit": {"tree": {"sha": tree(count)}}})
        if "/contents/" in path: return 0, json.dumps({"content": flow})
        cand = "2c" * 20 in path      # the candidate is green, main's own tests still run
        sha, run = ("2c" * 20 if cand else commits[-1][0]), ({"status": "completed", "conclusion": "success"} if cand else {"status": "in_progress", "conclusion": None})
        if "/check-runs" in path: return 0, json.dumps({"check_runs": [{"name": "tests", "head_sha": sha, "check_suite": {"id": 1}, **run}]})
        if "actions/runs" in path: return 0, json.dumps({"workflow_runs": [{"name": "tests", "check_suite_id": 1, "run_attempt": 1, **run}]})
        if re.search(r"/commits/\w+$", path):
            return 0, json.dumps({"sha": sha, "parents": [{"sha": commits[-1][1]}], "commit": {"tree": {"sha": tree(len(merged))}}})
        return 0, "{}"

    class Clock:
        time = staticmethod(lambda: clock[0])
        @staticmethod
        def sleep(s): clock[0] += s

    updated = []
    def update(pr, *args, **kwargs): updated.append(pr); return 0, "", ""
    def integrate(pr):      # the whole merge step of a task, as the runner calls it: nothing else fills the line
        with patch.object(R.remote, "pr_where", return_value=(pr, f"lane/{pr}", R.REPO)):
            try: return R.ci_integrate(pr, ".", None, sha=heads[str(pr)])
            except MG.GateUnreadable as e: return str(e)
    with patch.multiple(R, gh=gh, run=lambda cmd, **k: gh(*cmd[1:]) if cmd[0] == "gh" else (0, ""), carry_main_moves=lambda pr, br, wt, sha, log: sha, merge_ok_wait=lambda *a, **k: None,
                        merge_block=lambda *a, **k: "", mech_update=update, queue_merge_hold=lambda *a: None, read_checks=lambda *a: [{"name": "tests", "bucket": "pass"}], disable_auto=lambda *a: True, OWNER_GATE_NOTE=lambda *a, **k: None, ISSUE_LABELS=lambda *a: [],
                        _approver_files_read=lambda pr, log=None: ([{"path": f} for f in files[str(pr)]], {}, "ok")), \
         patch("review_log.head_covered", return_value=True), patch.object(MG, "APPROVER_NOTICE"), patch.object(merge_group, "CLOCK", Clock), \
         patch.dict(R.CFG, {"merge_group_size": 4}), patch.object(R.ghcache, "pr_rollup", return_value=None):
        first = integrate(1)
        assert "main CI is pending" in str(first) and merged == [] and not branches, ("the first goes its own way at once and has to wait for main", first)
        got = integrate(2)
    assert got == (0, "merged PR #2") and merged == ["1", "2"], (got, merged)
    assert updated == [1], "no branch update for the one that came into a group"
    assert len([b for b in branches if "merge-group/" in b]) == 1, "one candidate, one test run"
