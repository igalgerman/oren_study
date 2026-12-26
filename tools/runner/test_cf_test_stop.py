"""Factory Cloudflare test starts wait for the account's UTC reset (#6247)."""
import calendar
import os
import sys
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
    # No tester starts and no test verdict is made while the quota is used up: the PR is held.
    try:
        runner.remote_tester(6247, 1, "T2", start, lambda: {}, sleep, lambda: clock)
        raise AssertionError("tester started during the stop")
    except runner.TesterHeld as e:
        assert "#6247" in str(e)
    assert starts == []
    assert runner.tester.hold(1, clock) and "#6247" not in runner.tester.hold(1, reset)
    assert game_canary.run(home=home, now=reset, opener=send_canary, out=lambda _: None) == 1

    # The Codex tester path: nothing starts, no tested-file is written, so the first pass after the reset starts it.
    import codex_auto, codex_task, health_act
    env = type("Env", (), {"runs": home / "codex", "say": lambda self, m: None})()
    env.runs.mkdir()
    (env.runs / "approved-6247.json").write_text("{}")
    info = {"pr": 1, "sha": "a" * 40, "review": "TEST: T2"}
    with patch.object(codex_task, "Env", lambda: env), patch.object(codex_task, "approval", lambda e, n: {}), \
         patch.object(runner, "resume_lookup", lambda n: info), patch.object(runner, "resume_of", lambda i: ("merge",)), \
         patch.object(runner, "gh", lambda *a, **k: (0, "{}")), patch.object(runner.remote, "start", start):
        codex_auto.one_pass()
    assert starts == [] and not list(env.runs.glob("tested-*"))

    # No screen walk is dispatched and the after-merge step leaves a game issue for later (no sleep under the house lock).
    ran = []
    assert health_act.a_rerun_screens({"now": clock, "st": {}, "repo": "o/r", "gh": lambda *a: ran.append(a)})[0] is False
    from contextlib import nullcontext
    with patch("d1_meter_tick.time.time", lambda: clock), patch.object(sys.modules["runner_after"], "after_pending", lambda i: [{"number": 1}]), \
         patch.object(runner, "FileLock", lambda n: nullcontext()), patch.object(runner, "merged_is_game", lambda n: True), \
         patch.object(runner, "finish_issue", lambda *a, **k: ran.append(a)):
        runner.after_merge_step([])
    assert ran == []

    # The workflows get the reset time; a failed write is retried and alarmed once.
    written, told = [], []
    st = {"cf_tests_resume_at": reset}
    for ok in (False, False, True, True):
        meter.usage_alarms(clock, "d", st, lambda r, s, x, **k: told.append(s), home, lambda body, token: (500, {}), lambda: None,
                           lambda at: written.append(at) or ok)
    assert written == [reset] * 3, written
    assert told.count("workers-stop-var-d") == 1, told

    clock = reset - 60
    with patch.object(runner.time, "sleep", sleep), \
         patch.object(runner, "game_tree_file", lambda _: Path("fake-smoke.py")), \
         patch.object(runner, "run", lambda *a, **k: (starts.append(clock) or 0, "")):
        assert runner.live_proof()[0] is True
    assert starts == [reset]

print("PASS #6247 Cloudflare test starts wait until the UTC reset")
