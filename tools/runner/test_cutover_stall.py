"""#6265: exercise the watchdog GO tick with fake API reads and a fixed clock."""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "split"))
import go_line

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
            data = {"statuses": [{"context": "preview-compare", "state": preview}]}
        elif "/workflows/deploy.yml/runs" in path:
            data = {"total_count": 0}
        elif path.endswith("/variables/DEPLOY_ENABLED"):
            data = {"value": "1"}
        elif path in ("repos/o/i", "repos/o/g"):
            data = {"permissions": {"push": True}}
        else:
            assert "labels=P0" in path, path
            data = []
        return 0, json.dumps(data)
    return run


def scenario(preview_at_24h):
    alarms = []
    def tick(elapsed, preview):
        go_line.tick("o/i", "o/g", lambda: False, api(preview), lambda *_: {},
                     ask=lambda *_: None, open_q=lambda: False, now=NOW + elapsed,
                     alarm=lambda *args: alarms.append(args))
    with patch.dict(os.environ, {"RUNNER_RUNS": tempfile.mkdtemp(prefix="cutover-stall-")}):
        tick(0, "failure")
        tick(24 * HOUR - 1, "failure")
        assert not alarms, alarms
        tick(24 * HOUR, preview_at_24h)
        tick(25 * HOUR, preview_at_24h)
    return alarms


alarms = scenario("failure")
assert len(alarms) == 1, alarms
message = alarms[0][2]
assert "mirror lag 0 (#854)" in message, message
assert "last preview comparison green (#1372)" in message, message

alarms = scenario("success")
assert not alarms, alarms
print("ok cutover stall (#6265)")
