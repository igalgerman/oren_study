"""Cloud review polling with a fake clock and GitHub responses."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="review-6536-")
os.environ["OREN_TEST"] = "1"
sys.argv.insert(1, "--dry-run")
import runner as R
import remote

sys.argv.remove("--dry-run")


class CloudReview(unittest.TestCase):
    def setUp(self):
        self.tick = 60
        self.starts = []
        self.comments = []
        self.notes = []
        self.reviews = []
        self.limit = False
        self.read_error = ""
        for name, substitute in (
            ("fresh_remote", lambda: remote),
            ("wait_note", lambda *a, **k: None),
            ("wait_done", lambda *a, **k: None),
            ("long_run_warn", lambda *a: None),
            ("note_tokens", lambda *a: None),
            ("note_skills", lambda *a: None),
            ("requeue_limit_hit", lambda: self.limit),
        ):
            self.enterContext(patch.object(R, name, substitute))
        self.enterContext(patch.object(R, "TOKEN_GRACE_S", 0))
        self.enterContext(patch.object(remote, "rest", self.read))
        self.enterContext(patch.object(remote, "sh", self.read_reviews))

    def read(self, run, kind, *args):
        if kind == "pr" and self.read_error:
            return 1, self.read_error
        return 0, json.dumps({"comments": self.comments if kind == "pr" else self.notes})

    def read_reviews(self, cmd):
        return 0, json.dumps(self.reviews)

    def start(self, *args):
        self.starts.append(self.tick)
        return {"ok": True}

    def sleep(self, seconds):
        self.tick += seconds

    def review(self, start=None, join=""):
        return R.cloud_review(
            1, 2, "", start or self.start, lambda since: remote.review_status(2, since=since, repo="test/repo"),
            task="Review the PR", join=join, clock=lambda: self.tick, sleep=self.sleep,
        )[:2]

    def note(self, body, login=None):
        return {"body": body, "author": {"login": login or R.trust.OWNER},
                "createdAt": "1970-01-01T00:01:00Z"}

    def test_issue_stuck_ends_wait_at_once(self):
        self.notes = [self.note("RESULT: STUCK reviewer could not read the diff")]
        body, verdict = self.review()
        self.assertIn("reviewer could not read the diff", body)
        self.assertEqual(verdict, "")
        self.assertEqual(self.tick, 60)

    def test_joined_stuck_review_gets_one_fresh_session(self):
        self.notes = [self.note("RESULT: STUCK reviewer could not read the diff")]

        def start(*args):
            result = self.start(*args)
            self.notes.clear()
            self.comments = [self.note("VERDICT: PASS")]
            return result

        self.assertEqual(self.review(start, join="1970-01-01T00:01:00Z"),
                         ("VERDICT: PASS", "VERDICT: PASS"))
        self.assertEqual(len(self.starts), 1)

    def test_pr_comment_verdict_formatting(self):
        for body in ("    VERDICT: PASS", "**VERDICT: PASS**", "**VERDICT:** PASS"):
            with self.subTest(body=body):
                self.comments = [self.note(body)]
                self.assertEqual(self.review(), (body, "VERDICT: PASS"))

    def test_pr_review_verdict_is_accepted(self):
        self.reviews = [{"user": {"login": R.trust.OWNER}, "submitted_at": "1970-01-01T00:01:00Z",
                         "state": "COMMENTED", "body": "**VERDICT:** PASS"}]
        self.assertEqual(self.review(), ("**VERDICT:** PASS", "VERDICT: PASS"))
        self.assertEqual(len(self.starts), 1)

    def test_untrusted_verdicts_are_ignored(self):
        self.comments = [self.note("VERDICT: PASS", "outsider")]
        self.reviews = [{"user": {"login": "outsider"}, "submitted_at": "1970-01-01T00:01:00Z",
                         "state": "COMMENTED", "body": "VERDICT: PASS"}]
        body, verdict = self.review()
        self.assertEqual(verdict, "")
        self.assertIn("untrusted author", body)

    def test_missing_verdict_report_is_reasked_once(self):
        def start(*args):
            result = self.start(*args)
            self.comments = [{**self.note("TEST: T0"),
                              "createdAt": R.time.strftime("%Y-%m-%dT%H:%M:%SZ", R.time.gmtime(self.tick))}]
            return result
        result = R.cloud_review(
            1, 2, "", start, lambda since: remote.review_status(2, since=since, repo="test/repo"),
            task="Review the PR", clock=lambda: self.tick, sleep=self.sleep,
        )
        self.assertEqual(len(self.starts), 2)
        self.assertLess(self.tick, 30 * 60)
        self.assertIn("no VERDICT line", result[1])

    def test_dead_or_stalled_session_retries_once(self):
        body, verdict = self.review()
        self.assertIn("silent", body)
        self.assertEqual(verdict, "")
        self.assertEqual(len(self.starts), 2)
        self.assertLessEqual(self.starts[1] - self.starts[0], 25 * 60)

    def test_limit_hit_session_retries_once(self):
        self.limit = True
        body, verdict = self.review()
        self.assertIn("usage limit", body)
        self.assertEqual(verdict, "")
        self.assertEqual(len(self.starts), 2)
        self.assertLess(self.tick, 30 * 60)

    def test_limit_retry_can_read_a_verdict_from_the_first_session(self):
        self.limit = True

        def start(*args):
            result = self.start(*args)
            if len(self.starts) == 2:
                self.comments = [self.note("VERDICT: PASS")]
            return result

        # The comment becomes visible on the retry but was created during the first attempt.
        self.assertEqual(self.review(start), ("VERDICT: PASS", "VERDICT: PASS"))
        self.assertEqual(len(self.starts), 2)

    def test_failed_pr_comment_read_reports_the_error(self):
        self.read_error = "read refused"
        body, verdict = self.review()
        self.assertEqual(verdict, "")
        self.assertIn("PR comments could not be read: read refused", body)
        self.assertEqual(len(self.starts), 1)

    def test_pr_comment_timeout_is_a_read_error(self):
        with patch.object(remote, "rest", side_effect=subprocess.TimeoutExpired("PR comments", 25)):
            body, verdict = self.review()
        self.assertEqual(verdict, "")
        self.assertIn("PR comments could not be read", body)
        self.assertEqual(len(self.starts), 1)
        self.assertLess(self.tick, 15 * 60)


if __name__ == "__main__":
    unittest.main()
