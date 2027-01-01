"""Repeated watchdog reads over stable inputs, with live action guards."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-6752-")

import blocker_hygiene
import freeze
import ghcache
import hand_review
import lane_count
import provider_run
import startup
import stuck_wire
import watchdog as W


class WatchdogReads(unittest.TestCase):
    def setUp(self):
        W._reuse.clear()
        self.runs = Path(tempfile.mkdtemp(prefix="watchdog-6752-"))
        runs = patch.object(W.R, "RUNS", self.runs)
        runs.start()
        self.addCleanup(runs.stop)

    def test_check_lanes_reuses_wait_with_a_known_empty_pr_list(self):
        issues = [{"number": 10, "labels": [], "updatedAt": "t1"}]
        with patch.object(freeze, "is_frozen", return_value=False), \
             patch.object(ghcache, "answer", return_value=(0, json.dumps(issues))), \
             patch.object(startup, "_cache", return_value={"prs": [], "open_prs": 0, "game": {"prs": [], "open_prs": 0}}), \
             patch.object(provider_run, "refusal_watch"), patch.object(provider_run, "extra_ready", return_value=[]), \
             patch.object(W, "refresh_governor"), patch.object(W, "zero_lanes_tick"), patch.object(W, "note_all_refused"), \
             patch.object(W.R, "guard_refused", return_value=False), patch.object(W.R, "pr_waits", return_value=True) as waits, \
             patch.object(W.R, "pass_now", side_effect=lambda rows, refuse: [] if refuse(10) else rows), \
             patch.object(W.R, "after_pending", return_value=[]):
            W.check_lanes([])
            waits.assert_called_once_with(10)
            waits.reset_mock()
            W.check_lanes([])
            waits.assert_not_called()

    def test_blockers_reparses_working_state_only_when_it_changes(self):
        path = self.runs / "working.json"
        path.write_text('{"held":[10]}', encoding="utf-8")
        with patch.object(startup, "_cache", return_value=None), patch.object(W.R, "DRY", False), \
             patch.object(W.importlib, "reload", side_effect=lambda m: m), \
             patch.object(blocker_hygiene, "tick", return_value=None) as tick, \
             patch.object(json, "loads", wraps=json.loads) as parse:
            W.blockers_tick()
            first = parse.call_count
            self.assertGreater(first, 0)
            parse.reset_mock()
            W.blockers_tick()
            self.assertLess(parse.call_count, first)
            path.write_text('{"held":[11,12]}', encoding="utf-8")
            W.blockers_tick()
            self.assertEqual(tick.call_args.args[4], {"held": [11, 12]})

    def test_blockers_reuses_references_but_observes_closed_blockers_reopening(self):
        cache = {"open_complete": True, "open": [{"number": 10, "body": "Blocked by: #11"}]}
        with patch.object(startup, "_cache", return_value=cache), patch.object(W.R, "DRY", False), \
             patch.object(W.importlib, "reload", side_effect=lambda m: m), \
             patch.object(blocker_hygiene, "in_line", wraps=blocker_hygiene.in_line) as parse, \
             patch.object(blocker_hygiene, "tick", return_value=None) as tick, \
             patch.object(W.OQ, "open_list", return_value=[]), patch("unblock_priority.tick"):
            W.blockers_tick()
            parse.assert_called_once()
            self.assertEqual(tick.call_args.args[3], {11})
            parse.reset_mock()
            W.blockers_tick()
            parse.assert_not_called()
            cache["open"].append({"number": 11, "body": ""})
            W.blockers_tick()
            self.assertEqual(tick.call_args.args[3], set())

    def test_review_gap_reuses_parsed_hand_review_history(self):
        hand_review.note(5, "abc", 10, "opus", "high", "gap", runs=self.runs)
        with patch.object(W.R, "gh", return_value=(0, "[]")), \
             patch.object(W, "_pl_read", return_value=(0, "[]")), \
             patch.object(W, "locked_issues", return_value=set()), \
             patch.object(json, "loads", wraps=json.loads) as parse:
            W.review_gap_tick(ts=[], seen_path=self.runs / "seen.json")
            first = self.hand_review_parses(parse)
            self.assertGreater(first, 0)
            parse.reset_mock()
            W.review_gap_tick(ts=[], seen_path=self.runs / "seen.json")
            self.assertLess(self.hand_review_parses(parse), first)

    def test_stuck_ladder_reuses_parsed_history_but_observes_new_starts(self):
        since = hand_review.iso()
        hand_review.note(5, "abc", 10, "opus", "high", "gap", since=since, runs=self.runs)
        now = hand_review._epoch(since)
        clock = [now]
        with patch.object(W, "_stuckl", {"last": 0, "idle": {}}), patch.object(W.time, "time", side_effect=lambda: clock[0]), \
             patch.object(W.R, "DRY", False), patch.object(stuck_wire, "terminals", return_value=[]) as terminals, \
             patch.object(W.importlib, "reload", side_effect=lambda m: m),              patch.object(startup, "_cache", return_value={"prs": []}), patch.object(W.OQ, "open_list", return_value=[]), \
             patch.object(W.R, "governor_now", return_value={"lanes": 1}), patch("stuck_wire.cards_now", return_value=set()), \
             patch("stuck_ladder.tick"), patch.object(json, "loads", wraps=json.loads) as parse:
            W.stuck_ladder_tick()
            first = self.hand_review_parses(parse)
            self.assertGreater(first, 0)
            parse.reset_mock()
            clock[0] += 60
            W.stuck_ladder_tick()
            self.assertLess(self.hand_review_parses(parse), first)
            self.assertEqual(terminals.call_count, 2)
            hand_review.note(6, "def", 11, "opus", "high", "gap", runs=self.runs)
            self.assertIn((6, "def"), hand_review.live(self.runs, now))

    def test_stuck_ladder_reuses_the_pr_age_calculation_until_the_pr_changes(self):
        since = hand_review.iso()
        now = hand_review._epoch(since)
        clock = [now]
        pr = {"number": 5, "headRefOid": "abc", "state": "OPEN", "updatedAt": since, "createdAt": since,
              "baseRefName": "main", "headRefName": "lane/10",
              "statusCheckRollup": [{"name": "tests", "conclusion": "SUCCESS"}]}
        cache = {"prs": [pr]}
        with patch.object(W, "_stuckl", {"last": 0, "idle": {}}), patch.object(W.time, "time", side_effect=lambda: clock[0]), \
             patch.object(W.R, "DRY", False), patch.object(stuck_wire, "terminals", return_value=[]), \
             patch.object(W.importlib, "reload", side_effect=lambda m: m), \
             patch.object(startup, "_cache", return_value=cache), patch.object(W.OQ, "open_list", return_value=[]), \
             patch.object(W.R, "governor_now", return_value={"lanes": 1}), patch("stuck_wire.cards_now", return_value=set()), \
             patch("stuck_ladder.tick"), patch.object(W.R, "pr_resume_info", return_value={"verdict": "VERDICT: PASS", "test": ""}) as info:
            W.stuck_ladder_tick()
            first = info.call_count
            self.assertGreater(first, 1)
            info.reset_mock()
            clock[0] += 60
            W.stuck_ladder_tick()
            self.assertLess(info.call_count, first)
            info.reset_mock()
            cache["prs"] = [{**pr, "headRefOid": "def"}]
            clock[0] += 60
            W.stuck_ladder_tick()
            self.assertEqual(info.call_count, first)

    @staticmethod
    def hand_review_parses(parse):
        return sum('"how": "gap"' in str(call.args[0]) for call in parse.call_args_list)

    def test_lane_count_uses_cached_issue_stamps_for_fix_lock_sweeps(self):
        lock = self.runs / "fixlock" / "42-abc.json"
        lock.parent.mkdir()
        lock.write_text('{"at":1000,"started":true}', encoding="utf-8")
        clock = [1100]
        issue = {"number": 42, "updatedAt": "t1", "labels": []}
        cache = {"ts": 1100, "open_complete": True, "open": [issue], "prs": []}
        with patch.object(W, "_fs", {"at": 0}), patch.object(W.time, "time", side_effect=lambda: clock[0]), \
             patch.object(ghcache, "_usable", return_value=cache), patch.object(ghcache, "_dirty_since", return_value=set()), \
             patch.object(ghcache, "view", return_value=cache), patch.object(lane_count, "tick"), \
             patch.object(W.importlib, "reload", side_effect=lambda m: m), patch.object(W, "_hand_sweep"), \
             patch.object(W, "_gh_read", return_value=(0, json.dumps([issue]))) as lists, \
             patch("remote.rest1", return_value=(0, '{"comments":[]}')) as comments:
            W.lane_count_tick()
            self.assertEqual(lists.call_count + comments.call_count, 1)
            clock[0] += 60
            W.lane_count_tick()
            self.assertEqual(lists.call_count + comments.call_count, 1)
            issue["updatedAt"] = "t2"
            clock[0] += 60
            W.lane_count_tick()
            self.assertEqual(comments.call_count, 2)


if __name__ == "__main__":
    unittest.main()
