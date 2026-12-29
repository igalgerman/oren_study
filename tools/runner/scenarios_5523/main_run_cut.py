# Run by ../test_5523_scenarios.py, inside its namespace (R, W, WORLD, steady, minutes, ...).
def scenario():
    """#6555 (29 Dec): the `tools` job of main's newest run hit its time limit: neither green nor red, nothing merged for 45 minutes and no alarm. Now its failed jobs run again once; cut again = ONE alarm."""
    import json, tempfile
    from pathlib import Path
    import main_red
    state, posts, alarms, attempt = Path(tempfile.mkdtemp()) / "main_red.json", [], [], [1]
    class Gh:
        REPO, CFG, ROOT = "o/r", {}, "."
        @staticmethod
        def run(cmd):
            path = next(a for a in cmd if a.startswith("repos/"))
            if "rerun-failed-jobs" in path: posts.append(path); attempt[0] = 2; return 0, "{}"
            if "/check-runs" in path: return 0, json.dumps({"check_runs": [{"name": n, "head_sha": "s" * 40, "status": "completed", "conclusion": c, "check_suite": {"id": 1}, "html_url": "u"} for n, c in (("tools", "cancelled"), ("tests", "failure"))]})
            if "/runs?head_sha=" in path: return 0, json.dumps({"workflow_runs": [{"id": 9, "check_suite_id": 1, "name": "tests", "status": "completed", "conclusion": "cancelled", "run_attempt": attempt[0], "html_url": "https://github.com/o/r/actions/runs/9"}]})
            if "/runs/9/jobs" in path: return 0, json.dumps({"jobs": [{"id": 3, "name": "tools", "conclusion": "cancelled"}]})
            if "/jobs/3/logs" in path: return 0, "2026-12-29T11:59:33.4644456Z == tools/runner/test_value_gate.py (1.2s)\n"
            raise AssertionError(cmd)
    io = main_red.default_io(Gh, lambda t: None, lambda sha, text: alarms.append(text))
    for m in range(0, 12, 2): main_red.run(Gh, lambda t: None, now=1_800_000_000 + m * 60, state_file=state, io=io)
    assert posts == ["repos/o/r/actions/runs/9/rerun-failed-jobs"], posts
    assert len(alarms) == 1 and "tools/runner/test_value_gate.py" in alarms[0] and "job tools" in alarms[0], alarms
