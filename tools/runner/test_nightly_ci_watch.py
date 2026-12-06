"""#2453 a failing nightly run alarms once (orchestrator + Slack/Dot); green, running, and an already-seen failure do not.
Run: python3 tools/runner/test_nightly_ci_watch.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import nightly_ci_watch as N

red = {"id": 7, "status": "completed", "conclusion": "failure", "name": "tests-nightly", "html_url": "https://x/7"}
green = {"id": 8, "status": "completed", "conclusion": "success"}
run = {"id": 9, "status": "in_progress", "conclusion": None}
t, seen = N.check([red], None); assert t and "NIGHTLY CI FAILED" in t and "7" in t and seen == 7, t
assert N.check([red], 7) == (None, 7), "the same failed run alarms once"
assert N.check([green, red], None)[0] is None, "the newest finished run decides: green after red = quiet"
assert N.check([run, red], None)[0] is not None, "a running run is skipped, the last finished one counts"
assert N.check([], None) == (None, None) and N.check(None, 3) == (None, 3)
sent, st = [], {}
get = lambda p: {"workflow_runs": [red]} if "tests-nightly.yml" in p else None
assert N.tick(st, get, sent.append, now=10_000) and len(sent) == 1
assert N.tick(st, get, sent.append, now=10_100) is None and len(sent) == 1, "reads GitHub at most hourly"
assert N.tick(st, get, sent.append, now=20_000) is None and len(sent) == 1, "the same run is not alarmed twice"
assert N.tick({}, lambda p: 1 / 0, sent.append, now=1) is None, "never raises"
print("test_nightly_ci_watch: ok")
