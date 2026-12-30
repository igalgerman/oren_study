"""A stored review resume only skips the worker while its PR is open (#6612)."""
import json
import os
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-6612-")
import runner as R


class StaleReviewResume(unittest.TestCase):
    def test_follow_up_after_merge_starts_worker(self):
        for queued in (False, True):
            with self.subTest(queued=queued):
                self.run_case("merged", "Fix round 2026-12-29 21:54: follow-up work", "worker", queued=queued)

    def test_merge_without_follow_up_goes_to_proof_and_close(self):
        self.run_case("merged", "", "close")

    def test_open_pr_still_resumes_review(self):
        self.run_case("open", "", "review")

    def run_case(self, pr_state, body, expected, *, queued=False):
        n = 5842
        issue = {"number": n, "labels": ["ready-for-agent", "pack"]}
        if not queued:
            issue["body"] = body
        pr = {"number": 6346, "mergedAt": "2026-12-29T19:00:00Z", "headRefName": "lane/5842"}
        R.set_resume(n, "review", "", "a" * 40)

        def lookup(n, run=None, state="open", merged_since=None, **kwargs):
            if state == pr_state and (not merged_since or pr["mergedAt"] >= merged_since):
                return pr, R.REPO
            return None, None

        def gh(*args, **kwargs):
            if args[0] == "api" and "/timeline?" in args[1]:
                return 0, "[]"
            if args[:2] == ("issue", "view"):
                return 0, json.dumps({"state": "OPEN", "body": body})
            return 0, ""

        events = []
        def worker(n, *args, on_start, **kwargs):
            on_start({"session": "worker-5842"})
            events.append("worker")
            raise R.Blocked("worker reached")

        close = Mock(side_effect=lambda *a, **k: events.append("close") or True)
        def review(*args, **kwargs):
            events.append("review")
            raise R.Blocked("review reached")

        with patch.object(R.remote, "find_pr_repo", side_effect=lookup), patch.object(R.remote, "checkout_for", return_value=(".", "", "")), patch.multiple(
            R, run=Mock(return_value=(0, "")), gh=gh, main_red_admission=Mock(return_value=""),
            block=Mock(), set_labels=Mock(), governor_now=Mock(return_value={}),
            remote_worker=worker, finish_issue=close, deploy_text=Mock(return_value="deployed"),
            merged_proof=Mock(return_value=" merge proof"), live_proof_retry=Mock(return_value=(True, "LIVE: proof")),
            remove_worktree=Mock(), close_windows=Mock(), take_answer=Mock(return_value=None),
            relay_report=Mock(), ensure_pr_ready=Mock(return_value=6346 if pr_state == "open" else None),
            main_red_gate=review,
        ):
            result = R.process_locked(issue, "remote")
        self.assertEqual(events, [expected], result)
        self.assertFalse((R.RUNS / str(n) / "resume").exists())
        if expected == "close":
            self.assertTrue(result.startswith("DONE"), result)
            self.assertIn("merge proof", close.call_args.args[1])
            self.assertEqual(close.call_args.kwargs["live"], (True, "LIVE: proof"))


if __name__ == "__main__":
    unittest.main()
