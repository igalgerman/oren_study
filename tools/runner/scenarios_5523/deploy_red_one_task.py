def scenario():
    """#5694 (24 Dec): a failed deploy job files its own 'Deploy failed' P0; the main-red alarm read the same check and filed a second one. Only `tests` and `kidname` make main red."""
    global R, T0, json
    import main_red as MR
    sha, checks, filed = "c" * 40, {"tools": "success", "deploy": "failure"}, []
    suite = {"tools": 1, "deploy": 2}
    class GH:
        REPO, CFG, ROOT = R.REPO, {"main_red_min": 30}, R.ROOT
        @staticmethod
        def run(cmd):
            if "/check-runs?" in cmd[-1]: return 0, json.dumps({"check_runs": [{"name": n, "head_sha": sha, "status": "completed", "conclusion": c, "html_url": "u", "check_suite": {"id": suite[n]}} for n, c in checks.items()]})
            if "/actions/runs?" in cmd[-1]: return 0, json.dumps({"workflow_runs": [{"check_suite_id": 1, "name": "tests"}, {"check_suite_id": 2, "name": "deploy"}]})
            return 0, "[]"
    io = MR.default_io(GH, lambda m: None)._replace(file=lambda title, body, labels: filed.append(title) or 900, rerun=None)
    state = R.RUNS / "main_red_5694.json"
    look = lambda minutes: MR.run(GH, lambda m: None, now=T0 + minutes * 60, state_file=state, io=io)
    assert [look(m) for m in (0, 31, 90)] == ["green"] * 3 and not filed, f"a failed deploy opened a main-red task: {filed}"
    checks["tools"] = "failure"
    assert look(100) == "waiting" and look(131) == "filed" and len(filed) == 1 and "tools" in filed[0] and "deploy" not in filed[0], filed
