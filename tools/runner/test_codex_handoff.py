"""Codex's hand claim and the normal lane, proof, and inbox wait paths."""
from contextlib import nullcontext
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp()

import codex_task as T
import groom
import runner as R
import review_log
import runner_after
import runner_picks
import task_trigger


class IssueAPI:
    def __init__(self, labels):
        self.labels = set(labels)
        self.events = []

    def label(self, event, actor=42):
        (self.labels.add if event == "labeled" else self.labels.discard)("hand")
        self.events.append({"id": len(self.events) + 1, "event": event,
                            "actor": {"id": actor, "type": "Bot" if actor == 42 else "User"}, "label": {"name": "hand"}})

    def sh(self, cmd, cwd=None):
        if cmd[1:3] == ["api", "user"]:
            return 1, "403: Resource not accessible by integration"
        if cmd[1] == "api":
            if "--slurp" in cmd:
                return 1, "unknown flag: --slurp"
            assert "--paginate" in cmd and cmd[cmd.index("--jq") + 1] == ".[] | @json", cmd
            return 0, "\n".join(map(json.dumps, self.events))
        if cmd[1:3] == ["pr", "list"]:
            assert cmd[cmd.index("--head") + 1] == "lane/7", cmd
            return 0, json.dumps([{"state": "MERGED", "isDraft": False}])
        if cmd[1:3] == ["issue", "view"]:
            return 0, json.dumps({"state": "OPEN", "title": "Task", "labels": [
                {"name": label} for label in self.labels]})
        if "--add-label" in cmd:
            self.label("labeled")
        elif "--remove-label" in cmd:
            self.label("unlabeled")
        else:
            raise AssertionError(cmd)
        return 0, ""


class CodexHandoff(unittest.TestCase):
    def env(self, api):
        return SimpleNamespace(repo="example/test", runs=Path(tempfile.mkdtemp()) / "codex", sh=api.sh, say=self.fail)

    def test_running_task_blocks_lane_then_open_pr_returns_to_normal_flow(self):
        api = IssueAPI(["ready-for-agent", "creator:runner"])
        env = self.env(api)
        task = lambda: {"number": 7, "labels": sorted(api.labels), "state": "OPEN"}
        pick = lambda: runner_picks.ready_issues([task()], open_nums=set(), nice=set())

        T.claim_hand(env, 7)
        self.assertEqual(pick(), [])
        self.assertEqual(task_trigger.taken([task()], env.runs.parent), {7})
        T.handoff_after_delivery(env, 7)
        self.assertTrue(T.handed(env, 7))
        self.assertEqual(pick(), [task()])
        for n, verdict, expected in ((7, "", "review"), (8, "VERDICT: FIX", "fix"),
                                     (9, "VERDICT: PASS", "merge")):
            item = {**task(), "number": n}
            with patch.object(R, "RUNS", env.runs):
                self.assertEqual(R.open_pr_resumes([item], lambda _: {"pr": 41, "verdict": verdict}), [item])
            self.assertEqual((env.runs / str(n) / "resume").read_text(), expected)

        pr = {"number": 41, "state": "MERGED", "headRefName": "lane/7"}
        ctx = {"issues": {7: task()}, "merged": {41: pr}, "running": set()}
        self.assertEqual(groom.group_in(ctx, 7), "ordinary")
        self.assertEqual(groom.proof_proposals(ctx, [7])[0]["evidence"][0]["ref"], 41)
        # A watchdog merge can have a review record without a lane's review_pass event.
        review_log.record(41, "a" * 40, "opus", "medium", "review", "pass", env.runs.parent)
        # A later Codex start after the merge deletes the handoff mark; the approval record stays.
        T.record_approval(env, 7, "words")
        T.record_approval(env, 7, "new words")
        self.assertFalse(T.handed(env, 7))
        with (patch.object(R, "RUNS", env.runs.parent),
              patch.dict(runner_after.AFTER_SEEN, clear=True),
              patch.object(R.remote, "pr_for", return_value=(None, None)),
              patch.object(R.remote, "find_pr_repo", return_value=(
                  {"number": 41, "mergedAt": "2026-12-29T10:41:00Z", "headRefName": "lane/7"}, R.REPO)),
              patch.object(R, "reopened_at", return_value=""),
              patch.object(R, "FileLock", return_value=nullcontext()),
              patch.object(R, "merged_is_game", return_value=False),
              patch.object(R, "merged_proof", return_value=" Proof from PR #41."),
              patch.object(R, "gh", side_effect=lambda *args: (
                  (0, json.dumps({"state": "OPEN", "labels": []})) if args[:2] == ("issue", "view")
                  else (0, "open") if args[0] == "api" else (0, ""))) as gh,
              patch.object(R, "pr_live_check", return_value=(True, "LIVE: acceptance verified")),
              patch.object(R.starts, "end_run"),
              patch.object(R, "log_line")):
            self.assertIn("its PR #41 is merged", R.after_hold(7))
            self.assertEqual(runner_after.after_pending([task()]), [task()])
            runner_after.after_merge_step([task()])
            runner_after.after_merge_step([task()])
        closes = [call.args for call in gh.call_args_list if call.args[:2] == ("issue", "close")]
        self.assertEqual(len(closes), 1)
        self.assertEqual(closes[0][2], "7")
        self.assertIn("Proof from PR #41", closes[0][-1])
        self.assertIn("LIVE: acceptance verified", closes[0][-1])

    def test_reconciles_merged_pr_after_missed_handoff(self):
        api = IssueAPI(["ready-for-agent"])
        env = self.env(api)
        T.claim_hand(env, 7, pr=41)
        cache = {"prs": [{"number": 41, "state": "MERGED", "headRefName": "lane/7"}]}

        T.reconcile_hands(env, cache, lambda pid: True)
        self.assertIn("hand", api.labels)
        T.reconcile_hands(env, cache, lambda pid: False)
        T.reconcile_hands(env, cache, lambda pid: False)
        self.assertNotIn("hand", api.labels)
        self.assertEqual(len(api.events), 2)

    def test_independent_hand_survives(self):
        for added_by in ("existing", "person", "role"):
            with self.subTest(added_by=added_by):
                api = IssueAPI(["hand"] if added_by == "existing" else [])
                env = self.env(api)
                T.claim_hand(env, 7)
                if added_by != "existing":
                    actor = 2 if added_by == "person" else 42
                    api.label("unlabeled", actor=actor)
                    api.label("labeled", actor=actor)
                T.release_hand(env, 7)
                self.assertIn("hand", api.labels)

    def test_person_who_labels_during_claim_keeps_hand(self):
        class ConcurrentLabelAPI(IssueAPI):
            def sh(self, cmd, cwd=None):
                if "--add-label" in cmd:
                    self.label("labeled", actor=2)
                    return 0, ""
                return super().sh(cmd, cwd)

        api = ConcurrentLabelAPI([])
        env = self.env(api)
        messages = []
        env.say = messages.append
        T.claim_hand(env, 7)
        T.handoff_after_delivery(env, 7)
        self.assertIn("hand", api.labels)
        self.assertIn("no unique App hand event confirmed", messages[0])

    def test_failed_fix_fallback_preserves_external_hand_across_retry(self):
        api = IssueAPI(["hand"])
        env = self.env(api)
        T.claim_hand(env, 7, pr=41)

        def handoff(n, *, remove_hand=True):
            if remove_hand:
                api.label("unlabeled")
            return len(attempts) == 2

        attempts = [1]
        self.assertFalse(T.handoff_failed_fix(env, 7, handoff))
        attempts.append(2)
        self.assertTrue(T.handoff_failed_fix(env, 7, handoff))
        self.assertIn("hand", api.labels)
        # A legacy item has no durable ownership record and no Codex approval.
        self.assertTrue(T.handoff_failed_fix(env, 7, handoff))
        self.assertIn("hand", api.labels)

    def test_runner_hand_of_an_approved_task_comes_off_on_both_routes(self):
        def delivery(env):
            T.handoff_after_delivery(env, 7)

        def failed_fix(env):
            self.assertTrue(T.handoff_failed_fix(env, 7, lambda n, **kw: True))

        for route in (delivery, failed_fix):
            with self.subTest(route=route.__name__):
                api = IssueAPI([])
                env = self.env(api)
                T.record_approval(env, 7, "words")
                api.label("labeled")          # the runner (the App), before codex_task starts
                T.claim_hand(env, 7, pr=41)
                route(env)
                self.assertNotIn("hand", api.labels)

    def test_person_hand_and_park_stay_on_an_approved_task(self):
        for actor, labels in ((2, []), (42, ["blocked"])):
            with self.subTest(actor=actor, labels=labels):
                api = IssueAPI(labels)
                env = self.env(api)
                T.record_approval(env, 7, "words")
                api.label("labeled", actor=actor)
                T.claim_hand(env, 7, pr=41)
                T.handoff_after_delivery(env, 7)
                self.assertTrue(T.handoff_failed_fix(env, 7, lambda n, **kw: True))
                self.assertIn("hand", api.labels)

    def test_reconcile_releases_an_old_task_without_a_claim_once(self):
        api = IssueAPI([])
        env = self.env(api)
        T.record_approval(env, 7, "words")
        api.label("labeled")
        cache = {"prs": [], "open": [{"number": 7, "labels": [{"name": "hand"}]}]}      # its PR left the cached list
        T.reconcile_hands(env, cache, lambda pid: False)
        T.reconcile_hands(env, cache, lambda pid: False)
        self.assertNotIn("hand", api.labels)
        self.assertEqual(len(api.events), 2)
        self.assertTrue(T.handed(env, 7))

    def test_inbox_omits_running_and_pr_tasks_including_queued_comment_alerts(self):
        tasks = [{"number": n, "state": "OPEN", "body": "", "labels": ["blocked"]}
                 for n in (7, 8, 9)]
        tasks[1]["open_pr"] = True
        sent = []
        state = {"comment_review": {"7": 1, "8": 1}}
        groom.inbox_waits(1800000000, tasks, state, sent.append, lambda _: None, running={7})
        self.assertEqual(len(sent), 1)
        self.assertIn("#9", sent[0])
        self.assertNotIn("#7", sent[0])
        self.assertNotIn("#8", sent[0])


if __name__ == "__main__":
    unittest.main()
