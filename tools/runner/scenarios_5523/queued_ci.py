# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#5829 (24 Dec): the CI checks of a reviewed PR wait in GitHub's queue for 3 hours: five tasks were marked 'CI timed out' that day. The real CI wait keeps
    waiting until GitHub's own auto-merge lands the PR."""
    global CLOCK, R, json, time
    sha, t0 = "a" * 40, CLOCK[0]
    def gh(*a, **k):
        done = CLOCK[0] - t0 > 3 * 3600
        if a[:2] == ("pr", "checks"): return 8, '[{"name":"tests","bucket":"pending"}]'
        return 0, json.dumps({"state": "MERGED" if done else "OPEN", "mergeable": "MERGEABLE", "headRefOid": sha})
    for k, v in {"gh": gh, "run": lambda *a, **k: (0, ""), "carry_main_moves": lambda pr, br, wt, sha, log=None: sha, "merge_ok_wait": lambda *a, **k: None, "merge_block": lambda *a, **k: "",
                 "mech_update": lambda *a, **k: (0, "", ""), "APPROVER_NOTICE": lambda *a, **k: None}.items(): setattr(R, k, v)
    R.ghcache.pr_rollup = lambda *a, **k: None
    __import__("review_log").head_covered = lambda *a, **k: True
    time.sleep = lambda s: CLOCK.__setitem__(0, CLOCK[0] + s)
    rc, out = R._ci_integrate(5829, "", R.RUNS / "x.log", None, sha, 9, "lane/5829")
    assert rc == 0 and CLOCK[0] - t0 > 3 * 3600, (rc, out, CLOCK[0] - t0)
    assert "still queued or running" in (R.RUNS / "x.log").read_text(encoding="utf-8"), "the long wait is written in the run log"
