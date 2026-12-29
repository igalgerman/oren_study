# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6547 (PR 6202): the health ladder re-ran the failed `tests` run of an OLD commit, which cancelled the run of the new one. Only the current head's run is re-run."""
    import health_act as HA
    sent = []
    def gh(path, method="GET", fields=None, owner=False):
        if method == "GET": return {"head": {"sha": "b" * 40}}
        sent.append(path); return {}
    run = lambda i, sha: {"id": i, "name": "tests", "head_branch": "lane/6", "event": "pull_request", "conclusion": "failure", "run_attempt": 1, "head_sha": sha}
    env = {"gh": gh, "repo": "o/r", "now": 1, "st": {}, "cache": {"prs": [{"number": 6, "headRefName": "lane/6", "labels": []}]}, "runs": [run(1, "a" * 40)]}
    assert HA.a_rerun_pr(env)[0] is False and not sent, sent
    env["runs"] = [run(1, "a" * 40), run(2, "b" * 40)]
    assert HA.a_rerun_pr(env)[0] is True and sent == ["repos/o/r/actions/runs/2/rerun-failed-jobs"], sent
