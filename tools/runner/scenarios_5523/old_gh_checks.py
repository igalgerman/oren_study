# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5949 (25 Dec): the server's gh 2.45.0 has no --json on `pr checks`: a finished test run was read as 'no checks' and the task ended STUCK with 'CI timed out'.
    Finished tests are acted on; a read that fails to the end of the wait is said as that."""
    global R, REAL_GH, REAL_RUN, T0, ghcache, iso, json, subprocess, tempfile
    import budget, review_log
    sha, tests = "a" * 40, {}
    def old_gh(argv, *a, **k):
        a_, done = [str(x) for x in argv], lambda rc, out="", err="": subprocess.CompletedProcess(argv, rc, out, err)
        if a_[0] != "gh": return done(1, "", "no processes in tests")
        if a_[1:3] == ["pr", "checks"]: return done(1, "", "unknown flag: --json")
        path = next((x for x in a_ if x.startswith("repos/")), "")
        if "/check-runs" in path:
            if tests["conclusion"] == "unreadable": return done(1, "", "gh: Server Error (HTTP 500)")
            return done(0, json.dumps({"check_runs": [{"name": "tools", "status": tests["status"], "conclusion": tests["conclusion"], "started_at": iso(T0), "check_suite": {"id": 1}}]}))
        if "/actions/runs" in path: return done(0, json.dumps({"workflow_runs": [{"check_suite_id": 1, "name": "tests"}]}))
        if path.endswith("/pulls/9"): return done(0, json.dumps({"number": 9, "state": "open", "head": {"sha": sha, "ref": "lane/701"}, "mergeable": True}))
        return done(1, "", "gh: Not Found (HTTP 404)")
    subprocess.run, R.gh, R.run = old_gh, REAL_GH, REAL_RUN
    budget.graphql_room = lambda *a, **k: False
    ghcache.pr_rollup = lambda *a, **k: None
    review_log.head_covered = lambda *a, **k: True
    R.remote.pr_where = lambda *a, **k: (9, "lane/701", R.REPO)
    R.carry_main_moves = lambda pr, br, wt, sha, log: sha
    R.merge_ok_wait, R.disable_auto = lambda *a, **k: None, lambda *a, **k: True
    R.merge_block, R.mech_update = lambda *a, **k: "", lambda *a, **k: (0, "", "")
    log = R.RUNS / "old_gh.log"
    def ends(status, conclusion):
        tests.update(status=status, conclusion=conclusion); log.write_text("", encoding="utf-8")
        return R.ci_integrate(701, tempfile.gettempdir(), str(log), None, sha)
    assert ends("completed", "failure") == (6, "CI RED\ntools")
    rc, out = ends("completed", "success"); assert rc == 7 and out.startswith("CI green"), (rc, out)      # seen as green; this GitHub takes no merge
    rc, out = ends("completed", "unreadable")
    assert rc == 7 and out.startswith("CI checks could not be read") and "HTTP 500" in R.integrate_failure(rc, out), (rc, out)
    assert "cannot read the checks of PR #9" in log.read_text(encoding="utf-8")
