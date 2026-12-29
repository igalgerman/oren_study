"""Repeated watchdog steps reuse unchanged read-only data and observe changed data."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-6591-")

import watchdog as W
import freeze
import provider_run
import startup
import stuck_wire


class WatchdogReuse(unittest.TestCase):
    def assert_reuses_payload(self, step, payload, changed):
        loads = json.loads
        parsed = []

        def observe(raw, *args, **kwargs):
            if raw in (payload[0], changed):
                parsed.append(raw)
            return loads(raw, *args, **kwargs)

        with patch.object(json, "loads", observe):
            step()
            self.assertIn(payload[0], parsed)
            parsed.clear()
            step()
            self.assertEqual(parsed, [])
            payload[0] = changed
            step()
            self.assertEqual(parsed, [changed])

    def test_check_lanes_reuses_open_issue_parse(self):
        payload = ['[{"number":6591,"labels":[]}]']
        seen = []
        with (
            patch.object(freeze, "is_frozen", return_value=False),
            patch.object(W.R.ghcache, "answer", side_effect=lambda *a: (0, payload[0])),
            patch.object(provider_run, "refusal_watch"),
            patch.object(provider_run, "extra_ready", return_value=[]),
            patch.object(W, "refresh_governor", side_effect=lambda issues: seen.append(issues[0]["number"])),
            patch.object(W, "zero_lanes_tick"),
            patch.object(W, "note_all_refused"),
            patch.object(W.R, "pass_now", return_value=[]),
            patch.object(W.R, "after_pending", return_value=[]),
        ):
            self.assert_reuses_payload(lambda: W.check_lanes([]), payload, '[{"number":6592,"labels":[]}]')
        self.assertEqual(seen, [6591, 6591, 6592])

    def test_cleanup_reuses_issue_state_parse(self):
        row = dict(name="run-6591", address="run-test", state="live", status="working")
        payload = ['[{"number":6591,"state":"OPEN","labels":[]}]']
        with (
            patch.object(W.R, "gh", side_effect=lambda *a: (0, payload[0])),
            patch.object(W.R.FileLock, "held_by_other", return_value=False),
            patch.object(W.R, "hc") as hc,
            patch.object(W, "log"),
        ):
            self.assert_reuses_payload(lambda: W.cleanup([row]), payload, '[{"number":6591,"state":"CLOSED","labels":[]}]')
        self.assertEqual([call.args for call in hc.call_args_list], [("kill", "run-test"), ("rm", "run-test")])

    def test_review_gap_reuses_issue_labels(self):
        calls = []
        with (
            patch.object(W, "_pl_read", return_value=(0, "[]")),
            patch.object(W, "_gh_read", side_effect=lambda *a: (calls.append(a) or 0, "[]")),
            patch.object(W, "locked_issues", return_value=set()),
        ):
            for _ in range(2):
                W.review_gap_tick(ts=[], seen_path=Path(os.environ["RUNNER_RUNS"]) / "seen.json")
        self.assertLessEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
