"""The watchdog lane check uses the issue cache, with a live fallback."""
import json
import os
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

runs = Path(tempfile.mkdtemp(prefix="lane-reads-"))
os.environ["RUNNER_RUNS"] = str(runs)
os.environ["OREN_TEST"] = "1"
os.environ["OREN_HOME"] = str(runs)

import watchdog as W

R = W.R
issue = {"number": 7, "labels": [{"name": "ready-for-agent"}], "title": "Fixture",
         "createdAt": "", "updatedAt": "", "body": ""}
commands = []

def run(cmd, **kwargs):
    # Keep ghcache's real policy and replace the remote command boundary.
    def remote():
        commands.append(list(cmd))
        if cmd[1:3] == ["issue", "list"]:
            return 0, json.dumps([issue])
        assert cmd[1] == "api" and any("/issues?" in arg for arg in cmd), cmd
        return 0, "HTTP/2 200 OK\r\n\r\n" + json.dumps([{**issue, "title": "Live fixture"}])
    return R.ghcache.call(cmd, remote)

def snapshot(age, complete=True):
    R.ghcache.CACHE.write_text(json.dumps({
        "ts": time.time() - age, "open_complete": complete, "open": [issue],
        "prs": [], "closed": [],
    }), encoding="utf-8")

with patch.object(R, "run", run), patch.object(W, "refresh_governor") as governor, \
        patch.object(W, "zero_lanes_tick"), patch.object(R, "pass_now", side_effect=RuntimeError("stop after issues")):
    def tick():
        try:
            W.check_lanes([])
        except RuntimeError as err:
            assert str(err) == "stop after issues"
        else:
            raise AssertionError("lane readiness check did not run")

    snapshot(0)
    tick()
    assert commands == [], commands
    assert governor.call_args.args[0] == [{**issue, "labels": ["ready-for-agent"]}]
    for age, complete in [(0, False), (7200, True)]:
        commands.clear()
        snapshot(age, complete)
        tick()
        assert commands and all(cmd[1] == "api" for cmd in commands), commands
        assert governor.call_args.args[0][0]["title"] == "Live fixture"

print("ok #5847 lane issue list reuses a complete fresh snapshot")
