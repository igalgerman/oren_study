"""A merge resume with red CI gets one fix round per head and check result."""
import json
import os
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-6763-")
import runner as R


class RedMergeResume(unittest.TestCase):
    def test_red_resume_updates_main_and_fixes_once(self):
        n, pr = 6763, 6068
        sha = "a" * 40
        check = {"name": "tests", "status": "COMPLETED", "conclusion": "FAILURE"}
        snapshot = {"number": pr, "state": "OPEN", "headRefOid": sha,
                    "headRefName": "lane/6763", "baseRefName": R.BRANCH,
                    "statusCheckRollup": [check]}
        events = []
        comments = []

        def gh(*args, **kwargs):
            if args[:2] == ("issue", "comment"):
                comments.append(args[-1])
            if args[0] == "api" and ".head.sha" in args:      # #6748: the live head read (--jq)
                return 0, snapshot["headRefOid"]
            return 0, json.dumps(snapshot)

        def start():
            R.set_resume(n, "merge", "VERDICT: PASS\nTEST: T0", snapshot["headRefOid"])
            return R.process_locked({"number": n, "labels": ["pack"], "body": ""}, "remote")

        with patch.multiple(
            R, find_pr=Mock(return_value=pr), gh=gh, run=Mock(return_value=(0, "")),
            main_red_admission=Mock(return_value=""), main_red_gate=Mock(),
            main_red_checks=Mock(return_value=[]), not_here=Mock(return_value=""),
            governor_now=Mock(return_value={}), set_labels=Mock(), relay_report=Mock(),
            block=Mock(), pr_diff=Mock(return_value=""), live_tester_snapshot=Mock(return_value={}),
            queue_merge_hold=Mock(), disable_auto=Mock(return_value=True),
            mech_update=Mock(side_effect=lambda *a, **k: (events.append("update"), (0, "", ""))[1]),
            shared_fix_wait=Mock(return_value=False), wait_fix_lane=Mock(return_value=True),
            remote_task=Mock(side_effect=lambda *a, **k: events.append("fix") or "RESULT: DONE fixture"),
            resolve_cwd=Mock(return_value=(str(R.RUNS), "")),
            merge_round=Mock(side_effect=R.GateUnreadable("gate still waiting on red CI")),
        ), patch.object(R.remote, "pr_where", return_value=(pr, "lane/6763", R.REPO)), patch.object(
            R.pr_rest, "view", side_effect=lambda *a, **k: (0, json.dumps(snapshot)),
        ):
            first = start()
            second = start()
            self.assertEqual(events, ["update", "fix"], (first, second))
            self.assertTrue(first.startswith("WAITING"), first)
            self.assertTrue(second.startswith("WAITING"), second)
            self.assertEqual(sum("resuming at merge" in line for line in comments), 1)
            self.assertIn("CI check(s) tests failed", R.remote_task.call_args.args[1])
            R.merge_round.assert_not_called()

            check["conclusion"] = "TIMED_OUT"
            start()
            snapshot["headRefOid"] = "b" * 40
            start()
            self.assertEqual(events, ["update", "fix"] * 3)

            check["conclusion"] = "SUCCESS"
            R.merge_round.side_effect = R.GateUnreadable("ordinary merge gate reached")
            self.assertIn("ordinary merge gate reached", start())
            R.merge_round.assert_called_once()
            self.assertEqual(events, ["update", "fix"] * 3)


if __name__ == "__main__":
    unittest.main()
