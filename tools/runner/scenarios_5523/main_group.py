def scenario():
    """#6540 (29 Dec): eight reviewed green PRs stood in line, each for main's 9 to 16 minutes of tests. While main still tests, the runner merges two of them that share no file with it; the
    third, one on the same file, and every one after a red main wait for the next pass."""
    global R, json
    import re
    from unittest.mock import patch
    import merge as MG

    HEAD, sha = "a" * 40, lambda n: f"{n:040x}"
    main = [{"n": 11, "files": ["tools/m.py"], "run": ("in_progress", None)}, {"n": 10, "files": ["tools/old.py"], "run": ("completed", "success")}]      # newest first
    files = {}

    def gh(*args, **kwargs):
        if args[:2] == ("pr", "view"):
            return 0, json.dumps({"headRefOid": HEAD, "state": "OPEN", "body": "", "files": [{"path": f} for f in files[args[2]]],
                                  "statusCheckRollup": [{"name": "tests", "conclusion": "SUCCESS", "status": "COMPLETED", "startedAt": "2030-01-01T12:00:00Z"}]})
        if args[:2] == ("pr", "merge") and "--squash" in args:
            main.insert(0, {"n": 100 + int(args[2]), "files": files[args[2]], "run": ("queued", None)})
        if args[0] != "api": return 0, ""
        path = args[1]
        if m := re.search(r"/pulls/(\d+)(/files)?", path):
            fs = files[m[1]]
            return 0, json.dumps([{"filename": f, "status": "modified", "patch": "+x"} for f in fs] if m[2] else {"changed_files": len(fs)})
        if "/commits?" in path: return 0, "[]"
        if not (m := re.search(r"(?:/commits/|head_sha=)(\w+)", path)): return 0, "{}"
        i = 0 if m[1] == R.BRANCH else next(i for i, c in enumerate(main) if sha(c["n"]) == m[1])
        c = main[i]; status, end = c["run"]
        if "/check-runs" in path:
            tests = [{"name": "tests", "head_sha": sha(c["n"]), "status": status, "conclusion": end, "check_suite": {"id": 1}}] if status != "queued" else []
            return 0, json.dumps({"check_runs": [{"name": "name-check", "head_sha": sha(c["n"]), "status": "completed", "conclusion": "success", "check_suite": {"id": 2}}, *tests]})
        if "actions/runs" in path:
            return 0, json.dumps({"workflow_runs": [{"name": "tests", "check_suite_id": 1, "status": status, "conclusion": end, "run_attempt": 1},
                                                    {"name": "kidname", "check_suite_id": 2, "status": "completed", "conclusion": "success", "run_attempt": 1}]})
        return 0, json.dumps({"sha": sha(c["n"]), "parents": [{"sha": sha(main[i + 1]["n"])}] if i + 1 < len(main) else [], "commit": {"message": f"t (#{c['n']})"}, "files": [{"filename": f} for f in c["files"]]})

    def integrate(pr, *paths):
        files[str(pr)] = list(paths)
        with patch.multiple(R, gh=gh, run=lambda cmd, **k: gh(*cmd[1:]) if cmd[0] == "gh" else (0, ""), carry_main_moves=lambda *a: HEAD, merge_ok_wait=lambda *a, **k: None,
                            merge_block=lambda *a, **k: "", queue_merge_hold=lambda *a: None, mech_update=lambda *a: (0, "", ""), read_checks=lambda *a: [{"name": "tests", "bucket": "pass"}]), \
             patch("review_log.head_covered", return_value=True), patch.object(MG, "APPROVER_NOTICE"), patch.object(R.ghcache, "pr_rollup", return_value=None), \
             patch.object(R, "OWNER_GATE_NOTE", lambda *a, **k: None), patch.object(R.remote, "pr_where", return_value=(pr, "lane/5", R.REPO)):
            try: return R.ci_integrate(5, ".", None, sha=HEAD)[0]
            except MG.GateUnreadable as e: return str(e)

    assert "tools/m.py" in str(integrate(1, "tools/m.py")), "the same file as the commit under test"
    assert integrate(2, "tools/two.py") == 0 and integrate(3, "tools/three.py") == 0, "two PRs on their own files merge while main tests"
    assert "2 PRs already merged" in str(integrate(4, "tools/four.py")), "the third waits"
    main[2]["run"] = ("completed", "failure")
    assert "red" in str(integrate(4, "tools/four.py")) and len(main) == 4, "main turned red: nothing more merges"
