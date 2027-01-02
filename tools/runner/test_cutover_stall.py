"""#6265: exercise the watchdog GO tick with fake API reads and a fixed clock."""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "split"))
import go_line
go_line.read_rooms = lambda: {"App": 9000, "owner login": 4800}      # #6829
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cutover_stall

HOUR = 3600
NOW = 1_800_000_000


def api(preview):
    def run(cmd):
        path = next(arg for arg in cmd if arg.startswith("repos/"))
        if path.endswith("/commits/main"):
            data = {"sha": "head"}
        elif "/workflows/tests.yml/runs" in path:
            data = {"workflow_runs": [{"status": "completed", "conclusion": "success", "head_sha": "head"}]}
        elif path.endswith("/commits/head/status"):
            data = {"statuses": [{"context": "preview-compare", "state": preview}, {"context": "deploy-path", "state": "success"}]}
        elif "/workflows/deploy.yml/runs" in path:
            data = {"total_count": 0}
        elif path.endswith("/variables/DEPLOY_ENABLED"):
            data = {"value": "1"}
        elif path in ("repos/o/i", "repos/o/g"):
            data = {"permissions": {"push": True}}
        elif path.startswith("repos/o/i/issues?"):
            data = []      # no open canary P0
        else:
            assert path.startswith("repos/o/i/issues/"), path
            data = {"state": "closed", "labels": []}
        return 0, json.dumps(data)
    return run


def observe(samples, saved=None):
    alarms = []
    runs = Path(tempfile.mkdtemp(prefix="cutover-stall-"))
    if saved is not None:
        (runs / "cutover_stall.json").write_text(json.dumps(saved), encoding="utf-8")
    with patch.dict(os.environ, {"RUNNER_RUNS": str(runs)}):
        for elapsed, preview in samples:
            go_line.tick("o/i", "o/g", lambda: False, api(preview), lambda *_: {},
                         ask=lambda *_: None, open_q=lambda: False, now=NOW + elapsed,
                         alarm=lambda *args: alarms.append((elapsed, args[2])))
    return alarms


def scenario(preview_at_24h):
    return observe([(0, "failure"), (24 * HOUR - 1, "failure"),
                    (24 * HOUR, preview_at_24h), (25 * HOUR, preview_at_24h)])


alarms = scenario("failure")
assert len(alarms) == 1, alarms
elapsed, message = alarms[0]
assert elapsed == 24 * HOUR, alarms
assert "mirror lag 0 (#854)" in message, message
assert "last preview comparison green (#1372)" in message, message

alarms = scenario("success")
assert not alarms, alarms
alarms = observe((hour * HOUR, "pending" if hour % 2 else "success") for hour in range(73))
assert [elapsed for elapsed, _ in alarms] == [24 * HOUR], alarms

# A blocker replaced by a different one after the alarm starts a new window and alarms again.
alarms = observe([(0, "failure"), (24 * HOUR, "failure")],
                 saved={"blockers": ["no deploy running"], "since": NOW - 24 * HOUR, "alarmed": True})
assert [elapsed for elapsed, _ in alarms] == [24 * HOUR], alarms

# Two blockers that keep replacing each other keep the clock and alarm.
alarms = []
runs = tempfile.mkdtemp(prefix="cutover-stall-")
for hour in (0, 12, 24):
    name = "no deploy running" if hour == 12 else "mirror lag 0"
    cutover_stall.tick(runs, NOW + hour * HOUR, [(name, "#1", "bad")],
                       lambda *_: alarms.append(hour))
assert alarms == [24], alarms

for saved in (
    {"blockers": None, "since": NOW, "alarmed": False},
    {"blockers": ["mirror lag 0"], "since": "bad", "alarmed": False},
    {"blockers": ["mirror lag 0"], "since": NOW, "alarmed": "false"},
):
    alarms = observe([(0, "success"), (24 * HOUR, "success")], saved=saved)
    assert [elapsed for elapsed, _ in alarms] == [24 * HOUR], (saved, alarms)

print("ok cutover stall (#6265)")
