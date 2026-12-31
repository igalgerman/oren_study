"""The small-review decision at the runner's review boundary."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="small-review-runs-")
os.environ["OREN_TEST"] = "1"

import review_log
import small_review
import review_cut
import script_heads


PATCH = "@@ -1 +1 @@\n-old\n+new"


class SmallReviewTest(unittest.TestCase):
    def test_only_ordinary_readable_changes_qualify(self):
        def eligible(path="tools/ordinary.py", labels=(), patch=PATCH, **file):
            return small_review.eligible(labels, [{"path": path, "status": "modified", **file}], {path: patch})

        self.assertTrue(eligible())
        for label in ("core", "money", "security", "effort:high", "model:opus"):
            with self.subTest(label=label):
                self.assertFalse(eligible(labels=[label]))
        for path in ("tools/playlog.py", "tools/api_keys.py", "tools/backup.py",
                     ".claude/hooks/guard.py", "tools/runner/merge_rules.py",
                     "tools/runner/credit_cap.py"):
            with self.subTest(path=path):
                self.assertFalse(eligible(path))
        self.assertFalse(eligible(previous="tools/playlog.py"))
        self.assertFalse(eligible(patch=None))
        self.assertFalse(small_review.eligible(None, [], {}))


OLD = "1" * 40
NEW = "2" * 40
TREE = "3" * 40
BASE = "4" * 40
NEW_BASE = "5" * 40
DIFF = "diff --git a/tools/ordinary.py b/tools/ordinary.py\n" + PATCH
REPO = "example/project"
PR = 11
TASK = 42


class DecisionTest(unittest.TestCase):
    def setUp(self):
        self.runs = Path(tempfile.mkdtemp(prefix="small-review-"))
        self.runner = SimpleNamespace(
            CFG={}, RUNS=self.runs, REMOTE="origin", BRANCH="main",
            cur_repo=lambda: REPO, ISSUE_LABELS=lambda n: ["pack"],
            gh=Mock(return_value=(0, json.dumps({"head": {"sha": NEW},
                                               "base": {"ref": "main"}, "labels": []}))),
            _approver_files=lambda pr, log: ([{"path": "tools/ordinary.py", "status": "modified"}],
                                             {"tools/ordinary.py": PATCH}),
            head_oid_live=lambda pr: NEW, resolve_cwd=lambda repo: (self.runs, ""),
            remote=SimpleNamespace(MAX_CMD_CHARS=60000), run=Mock(side_effect=self.history),
        )
        self.patch = DIFF
        self.new_base = BASE
        self.conflict = False

    def history(self, command, **kwargs):
        self.assertEqual(command[0], "git")
        args = command[1:]
        if args[0] == "fetch" or args[:2] == ["merge-base", "--is-ancestor"]:
            return 0, ""
        if args[0] == "merge-base":
            return 0, BASE if args[1] == OLD else self.new_base
        if args[0] == "rev-list" or args[:2] == ["diff", "--name-only"]:
            return 0, ""
        if args[0] == "merge-tree":
            return (1, "conflict") if self.conflict else (0, TREE)
        if args[0] == "diff":
            if "-U0" in args:
                return 0, DIFF
            self.assertIn(TREE if self.new_base != BASE else OLD, args)
            self.assertIn(":(exclude,literal)oren2/index.html", args)
            return 0, self.patch
        self.fail(f"unexpected fake command {args}")

    def record(self, verdict, head=OLD, scope="full", model="opus"):
        self.assertTrue(review_log.record(PR, head, model, "medium", "review", verdict, self.runs,
                                          level="T1", scope=scope, scope_reason="test",
                                          repo=REPO, task=TASK, narrow=scope == "delta"))

    def prepare(self, **kwargs):
        return small_review.prepare(self.runner, TASK, PR, NEW, **kwargs)

    def test_first_review_is_full_and_needs_no_history_fetch(self):
        plan, source = self.prepare()
        self.assertEqual(plan["scope"], "full")
        self.assertIsNone(source)
        self.runner.run.assert_not_called()

    def test_fix_uses_only_new_patch_and_prior_points(self):
        self.record("fix")
        plan, source = self.prepare(points="Fix the empty list", points_head=OLD)
        self.assertIsNone(source)
        self.assertEqual(plan["scope"], "delta")
        self.assertEqual(plan["delta_patch"], DIFF)
        self.assertIn("Fix the empty list", plan["delta"])
        self.assertEqual(small_review.claim_options(plan), {"by_head": True})
        fallback = small_review.reported(plan, "REVIEW-SCOPE: full")
        self.assertEqual(fallback["scope"], "full")
        self.assertIsNone(fallback["delta_patch"])

    def test_cloud_delta_keeps_lines_and_quotes_after_command_line_conversion(self):
        from remote import one_line
        self.record("fix")
        self.patch = DIFF.replace("+new", '+new = "quoted"')
        plan, _ = self.prepare()
        message = one_line(small_review.cloud_delta(plan).replace('"', "'"))
        self.assertIn('␤-old␤+new = ␢quoted␢␤=== END DELTA ===', message)

    def test_clean_main_merge_carries_pass_and_keeps_test_level(self):
        self.record("pass")
        self.new_base = NEW_BASE
        self.patch = ""
        plan, source = self.prepare()
        why = small_review.carry(self.runner, PR, NEW, source)
        self.assertEqual(why, "same-own-lines")
        self.assertTrue(review_log.opus_pass(PR, NEW, self.runs))
        self.assertEqual(review_log.last_on_head(PR, NEW, self.runs)["level"], "T1")
        small_review.log_skip(PR, NEW, TASK, plan, why, self.runs)
        small_review.log_skip(PR, NEW, TASK, plan, why, self.runs)
        self.assertEqual(small_review.counts(review_log.rows(self.runs), 0, 10**12),
                         {(REPO, PR): {"full": 1, "skipped": 1}})

    def test_rebuild_keeps_pass_but_does_not_upgrade_model(self):
        self.record("pass", model="sonnet")
        self.patch = ""
        _, source = self.prepare()
        self.assertEqual(small_review.carry(self.runner, PR, NEW, source), "same-own-lines")
        self.assertEqual(review_log.pass_on_head(PR, NEW, self.runs), "pass")
        self.assertFalse(review_log.opus_pass(PR, NEW, self.runs))

    def test_pass_with_new_lines_requires_delta_and_no_pass_row(self):
        self.record("pass")
        self.new_base = NEW_BASE
        plan, source = self.prepare()
        self.assertEqual(plan["scope"], "delta")
        self.assertIsNone(source)
        self.assertFalse(review_log.pass_on_head(PR, NEW, self.runs))

    def test_unreadable_delta_falls_back_to_full_with_reason(self):
        self.record("fix")
        self.new_base = NEW_BASE
        self.conflict = True
        plan, source = self.prepare()
        self.assertIsNone(source)
        self.assertEqual(plan["scope"], "full")
        self.assertEqual(plan["scope_reason"], "main-merge-unreadable")
        self.assertIn("main-merge-unreadable", plan["delta"])

    def test_legacy_script_carry_cannot_cover_new_lines_after_a_scoped_pass(self):
        self.record("pass")
        script_heads.note(OLD, NEW, "fix", all_points=True, runs=self.runs)
        git = lambda args: self.history(["git", *args])
        self.assertFalse(review_cut.still_covers(PR, OLD, NEW, self.runs, {}, git, "origin/main"))
        self.assertTrue(review_cut.still_covers(PR, OLD, NEW, self.runs, {"small_review": False},
                                               git, "origin/main"))
        self.assertFalse(review_log.pass_on_head(PR, NEW, self.runs))

    def test_sync_carry_logs_a_skip_without_running_a_review(self):
        self.record("pass")
        self.patch = ""
        git = lambda args: self.history(["git", *args])
        self.assertTrue(small_review.record_sync_carry(self.runner, PR, OLD, NEW, git))
        self.assertEqual(small_review.counts(review_log.rows(self.runs), 0, 10**12),
                         {(REPO, PR): {"full": 1, "skipped": 1}})

    def test_latest_fix_never_carries_an_earlier_pass(self):
        self.record("pass")
        self.record("fix")
        self.patch = ""
        plan, source = self.prepare()
        self.assertIsNone(source)
        self.assertEqual(plan["scope"], "delta")
        self.assertEqual(plan["delta_patch"], "")
        self.assertIn("earlier findings", plan["delta"])

    def test_switch_and_uncertain_head_restore_the_existing_path(self):
        self.record("pass")
        self.runner.CFG["small_review"] = False
        self.assertEqual(self.prepare(), ({}, None))
        self.runner.gh.assert_not_called()
        self.runner.CFG["small_review"] = True
        self.runner.head_oid_live = lambda pr: OLD
        self.assertEqual(self.prepare(), ({}, None))
        self.runner.run.assert_not_called()

    def test_does_not_reuse_another_repos_review(self):
        review_log.record(PR, OLD, "opus", "medium", "review", "pass", self.runs,
                          scope="full", repo="other/project", task=TASK)
        plan, source = self.prepare()
        self.assertEqual(plan["scope_reason"], "no-recorded-review")
        self.assertIsNone(source)
        self.runner.run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
