"""Factory Cloudflare test starts wait for the account's UTC reset (#6247)."""
import calendar
import os
from pathlib import Path
import tempfile
from unittest.mock import patch

os.environ["OREN_TEST"] = "1"
home = Path(tempfile.mkdtemp(prefix="cf-test-stop-"))
os.environ["OREN_HOME"] = str(home)
os.environ["RUNNER_RUNS"] = str(home / "runs")

import d1_meter_tick as meter
import game_canary
import runner

reset = calendar.timegm((2026, 12, 27, 0, 0, 0))
clock = reset - 60
alarms = []
(home / "cf_read.token").write_text("FAKE")

def record(at, requests):
    def analytics(body, token):
        for dataset, dimension, rows in (
            ("workersInvocationsAdaptive", "scriptName", [("console", 20000)]),
            ("pagesFunctionsInvocationsAdaptiveGroups", "scriptName", [("game", requests - 20000)]),
            ("kvOperationsAdaptiveGroups", "actionType", []),
        ):
            if dataset in body["query"]:
                return 200, {"data": {"viewer": {"accounts": [{dataset: [
                    {"dimensions": {dimension: name}, "sum": {"requests": count}}
                    for name, count in rows
                ]}]}}}
        raise AssertionError(body)
    meter.tick(now=at, alarm=lambda rule, subject, text, **kw: alarms.append(text),
               token_home=home, read=lambda: (0, 0), usage_call=analytics)

record(clock - 7200, 79999)
assert not meter.cf_tests_resume_at(now=clock - 7200)
record(clock - 3600, 80000)
record(clock, 79000)
stops = [line for line in alarms if "tests are stopped" in line]
assert len(stops) == 1 and "80 percent" in stops[0] and "00:00 UTC" in stops[0], alarms

def sleep(seconds):
    global clock
    assert 0 < seconds <= 60
    clock += seconds

starts = []
def start(*args, **kwargs):
    starts.append(clock)
    return {"ok": False, "error": "fake start boundary"}

canary_calls = []

def send_canary(*args, **kwargs):
    canary_calls.append(clock)
    raise OSError("fake network boundary")

assert game_canary.run(home=home, now=clock, opener=send_canary) == 0
assert canary_calls == []
assert not (home / "game_health").exists()
assert meter.cf_tests_resume_at(now=reset - 1) == reset
assert not meter.cf_tests_resume_at(now=reset)

with patch.object(runner.time, "time", lambda: clock):
    # The tester cannot return a test verdict or start while quota is paused.
    def tester_sleep(seconds):
        assert not starts
        sleep(seconds)

    verdict = runner.remote_tester(6247, 1, "T2", start, lambda: {},
                                   tester_sleep, lambda: clock)
    assert starts == [reset] and verdict == ("tester start failed: fake start boundary", "")
    assert game_canary.run(home=home, now=clock, opener=send_canary, out=lambda _: None) == 1
    assert canary_calls == [reset]

    clock = reset - 60
    with patch.object(runner.time, "sleep", sleep), \
         patch.object(runner, "game_tree_file", lambda _: Path("fake-smoke.py")), \
         patch.object(runner, "run", lambda *a, **k: (starts.append(clock) or 0, "")):
        assert runner.live_proof()[0] is True
    assert starts == [reset, reset]

print("PASS #6247 Cloudflare test starts wait until the UTC reset")
