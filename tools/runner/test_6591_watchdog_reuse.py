"""#6591: a second run of a slow watchdog step over unchanged data reads or parses less; a changed item is read again; an edit is made only from a live read."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-6591-")

import watchdog as W
import blocker_hygiene
import freeze
import hand_review
import merge
import provider_run
import review_log
import startup


class Gh:
    """A fake gh: answers by (kind, command, number); counts every read."""

    def __init__(self):
        self.calls, self.issues, self.prs, self.stamp = [], {}, {}, "t1"

    def __call__(self, *args, **kw):
        self.calls.append(args)
        if args[:2] == ("issue", "list"):
            return 0, json.dumps([{"number": n, "labels": [{"name": x} for x in i.get("labels", [])], "body": i.get("body", ""),
                                   "updatedAt": i.get("updatedAt", self.stamp)} for n, i in self.issues.items() if i.get("state", "OPEN") == "OPEN"])
        if args[:2] == ("pr", "list"):
            return 0, json.dumps([{"number": n, **p} for n, p in self.prs.items()])
        if args[:2] == ("issue", "view"):
            i = self.issues[int(args[2])]
            return 0, json.dumps({"number": int(args[2]), "state": i.get("state", "OPEN"), "labels": [{"name": x} for x in i.get("labels", [])],
                                  "body": i.get("body", ""), "comments": [], "updatedAt": i.get("updatedAt", self.stamp)})
        if args[:2] == ("pr", "view"):
            return 0, json.dumps({"comments": [], "headRefOid": self.prs[int(args[2])]["headRefOid"]})
        return 0, "[]"

    def views(self, kind):
        return [a for a in self.calls if a[:2] == (kind, "view")]


class WatchdogReuse(unittest.TestCase):
    def setUp(self):
        W._reuse.clear()
        self.gh = Gh()
        p = patch.object(W.R, "gh", self.gh)
        p.start()
        self.addCleanup(p.stop)

    def test_review_log_is_parsed_once_until_it_changes(self):      # stuck_ladder_tick and review_gap_tick ask it per PR
        runs = Path(tempfile.mkdtemp(prefix="log-6591-"))
        log = runs / "review_log.jsonl"
        log.write_text('{"pr": 1, "head": "a", "kind": "review"}\n', encoding="utf-8")
        loads, parsed = json.loads, []
        with patch.object(json, "loads", lambda s, *a, **k: parsed.append(s) or loads(s, *a, **k)):
            self.assertTrue(review_log.logged(1, "a", runs))
            review_log.rows(runs)[0]["head"] = "changed by a caller"
            self.assertTrue(review_log.logged(1, "a", runs))
            self.assertEqual(len(parsed), 1)
            with open(log, "a", encoding="utf-8") as f: f.write('{"pr": 2, "head": "b", "kind": "review"}\n')
            self.assertTrue(review_log.logged(2, "b", runs))

    def test_cleanup_reads_no_full_issue_history(self):
        self.gh.issues = {10: {}, 9: {"state": "CLOSED"}}
        rows = [dict(name=f"run-{n}", address=f"tab-{n}", state="live", status="working") for n in (10, 9)]
        with patch.object(W.R.FileLock, "held_by_other", return_value=False), patch.object(W.R, "hc") as hc, patch.object(W, "log"):
            W.cleanup(rows)
        self.assertFalse([a for a in self.gh.calls if "all" in a])
        self.assertEqual([a[2] for a in self.gh.views("issue")], ["9"])      # only the number missing from the open list is confirmed
        self.assertEqual([c.args for c in hc.call_args_list], [("kill", "tab-9"), ("rm", "tab-9")])

    def test_cleanup_with_no_issue_window_reads_nothing(self):
        with patch.object(W.R, "hc") as hc, patch.object(W, "log"):
            W.cleanup([dict(name="issue-3", address="tab-3", state="exited")])
        self.assertEqual(self.gh.calls, [])
        self.assertEqual([c.args for c in hc.call_args_list], [("rm", "tab-3")])

    def test_cleanup_twice_over_unchanged_data_reads_less(self):
        self.gh.issues = {10: {}, 9: {'state': 'CLOSED'}}
        rows = [dict(name=f'run-{n}', address=f'tab-{n}', state='live', status='working') for n in (10, 9)]
        with patch.object(W.R.FileLock, 'held_by_other', return_value=False), patch.object(W.R, 'hc'), patch.object(W, 'log'):
            W.cleanup(rows)
            first = len(self.gh.views('issue'))
            W.cleanup(rows[:1])      # nothing changed since: the closed task's window is gone, the open one stays
        self.assertEqual((first, len(self.gh.views('issue'))), (1, 1))

    def test_review_start_reads_the_head_and_diff_live_every_time(self):
        with patch.object(W.R, 'head_oid_live', return_value='aaa') as head, patch.object(W.R, 'pr_diff', return_value='d') as diff, \
             patch('review_claim.take', return_value=('held', 'k')):
            W.R.review_start(10, 5, 'aaa', 'gap')
            W.R.review_start(10, 5, 'aaa', 'gap')
        self.assertEqual((head.call_count, diff.call_count), (2, 2))

    def test_merge_reads_the_head_live_every_time(self):
        W._reuse[('settle pr', 5)] = (('t1', 'a' * 40), time.time(), ([], 'a' * 40))      # a kept read of this PR exists
        seen = []
        def gh(*args, **kw):
            seen.append(args)
            return 0, json.dumps({'headRefOid': 'b' * 40})
        with patch.object(W.R, 'not_here', return_value=''), patch.object(W.R, 'merge_block', return_value='held') as block, \
             patch.object(merge, 'refuse', return_value=(1, 'held')):
            merge.merge_pr(5, gh=gh)
            merge.merge_pr(5, gh=gh)
        self.assertEqual(len(seen), 2)
        self.assertEqual([c.kwargs['sha'] for c in block.call_args_list], ['b' * 40] * 2)      # the live head, not the kept one

    def test_a_task_read_twice_in_a_pass_is_still_edited(self):
        self.gh.issues = {10: {}}
        cache = {'open_complete': True, 'open': [{'number': 10, 'body': '', 'labels': [], 'updatedAt': 't1'}]}
        fresh = []
        def judge(c, read, log, *, stale, **kw):
            read(10); read(10)
            fresh.append(not stale(10))
        with patch.object(startup, '_cache', return_value=cache), patch.object(W.importlib, 'reload', lambda m: m), \
             patch.object(blocker_hygiene, 'tick', return_value={}), patch.object(W, 'auto_wait_pass', side_effect=judge), \
             patch.object(W, 'tree_pass'), patch.object(W.R, 'DRY', False):
            W.blockers_tick()
        self.assertEqual(fresh, [True])
        self.assertEqual(len(self.gh.views('issue')), 1)

    def test_review_gap_does_not_reread_an_unchanged_pending_pr(self):
        self.gh.prs = {5: {"headRefOid": "aaa", "updatedAt": "t1", "isDraft": True}}
        pending = [{"pr": 5, "head": "aaa", "n": 10, "how": "gap", "since": "2026-01-01T00:00:00Z", "id": "x"}]
        def run():
            W.review_gap_tick(ts=[], seen_path=Path(os.environ["RUNNER_RUNS"]) / "seen.json")
        with patch.object(hand_review, "pending", return_value=pending), patch.object(hand_review, "_too_old", return_value=False), \
             patch.object(W, "_pl_read", return_value=(0, "[]")), patch.object(W, "locked_issues", return_value=set()):
            self.gh.issues = {10: {}}
            run()
            first = len(self.gh.views("pr")) + len(self.gh.views("issue"))
            run()
            self.assertEqual(len(self.gh.views("pr")) + len(self.gh.views("issue")), first)
            self.gh.prs[5]["updatedAt"] = "t2"
            run()
            self.assertEqual(len(self.gh.views("pr")), 2)

    def test_check_lanes_reuses_a_wait_until_the_issue_or_its_pr_changes(self):
        self.gh.issues = {10: {}, 11: {}}
        self.gh.prs = {5: {"headRefName": "lane/10", "headRefOid": "aaa", "updatedAt": "t1", "body": ""}}
        asked = []
        def pick(issues, refuse=None, **kw):
            return [(i, None) for i in issues if not refuse(i["number"])]
        with patch.object(freeze, "is_frozen", return_value=False), patch.object(W.R.ghcache, "answer", return_value=None), \
             patch.object(startup, "_cache", side_effect=lambda: {"prs": [{"number": n, **p} for n, p in self.gh.prs.items()]}), \
             patch.object(provider_run, "refusal_watch"), patch.object(provider_run, "extra_ready", return_value=[]), \
             patch.object(W, "refresh_governor"), patch.object(W, "zero_lanes_tick"), patch.object(W, "note_all_refused"), \
             patch.object(W.R, "guard_refused", return_value=False), patch.object(W.R, "queue_holds", return_value=False), \
             patch.object(W.R, "pr_waits", side_effect=lambda n: asked.append(n) or True), \
             patch.object(W.R, "pass_now", side_effect=pick), patch.object(W.R, "after_pending", return_value=[]):
            W.check_lanes([])
            W.check_lanes([])
            self.assertEqual(sorted(asked), [10, 11])
            self.gh.prs[5]["headRefOid"] = "bbb"
            W.check_lanes([])
            self.assertEqual(sorted(asked), [10, 10, 11])
            self.gh.issues[11]["updatedAt"] = "t2"
            W.check_lanes([])
            self.assertEqual(sorted(asked), [10, 10, 11, 11])

    def test_blockers_reuses_an_unchanged_read_and_never_edits_from_it(self):
        self.gh.issues = {10: {}}
        cache = {"open_complete": True, "open": [{"number": 10, "body": "", "labels": [], "updatedAt": "t1"}]}
        fresh = []
        def judge(c, read, log, *, stale, **kw):
            read(10)
            fresh.append(not stale(10))
        with patch.object(startup, "_cache", return_value=cache), patch.object(W.importlib, "reload", lambda m: m), \
             patch.object(blocker_hygiene, "tick", return_value={}), patch.object(W, "auto_wait_pass", side_effect=judge), \
             patch.object(W, "tree_pass"), patch.object(W.R, "DRY", False):
            W.blockers_tick()
            W.blockers_tick()
            self.assertEqual(len(self.gh.views("issue")), 1)
            self.assertEqual(fresh, [True, False])
            W.blockers_tick()      # the refused edit dropped the kept read: live again
            self.assertEqual(fresh, [True, False, True])
            cache["open"][0]["updatedAt"] = "t2"
            W.blockers_tick()
            self.assertEqual(len(self.gh.views("issue")), 3)

    # ---------- #6691: the second round ----------
    def test_reap_reads_no_full_issue_history_and_reads_live_before_the_kill(self):
        self.gh.issues = {10: {}, 9: {"state": "CLOSED"}}
        rows = [dict(name=f"run-{n}", address=f"tab-{n}", state="live") for n in (10, 9)]
        killed = []
        def reap(now): return W.reap_tick(rows, now=now, hc=lambda *a, **k: killed.append(a) or (0, ""), say=lambda t: None, holder=0)
        W.closed_seen.clear()
        with patch.object(W, "log"):
            self.assertEqual(reap(1000.0), [])
            self.assertEqual(reap(1060.0), [])
            self.assertEqual(len(self.gh.views("issue")), 1)      # the closed task is read once; the open one comes from the list
            self.assertFalse([a for a in self.gh.calls if "all" in a])
            self.assertEqual(reap(5000.0), [("tab-9", 9)])
        self.assertEqual(len(self.gh.views("issue")), 2)      # read live again right before the kill
        self.assertEqual(killed, [("kill", "tab-9")])

    def test_check_lanes_asks_once_about_an_unchanged_task_with_no_wait(self):      # the common case: a ready task with no PR
        self.gh.issues = {10: {}}
        self.gh.prs = {5: {"headRefName": "lane/99", "headRefOid": "aaa", "updatedAt": "t1", "body": ""}}
        asked = []
        def pick(issues, refuse=None, **kw):
            return [(i, None) for i in issues if not refuse(i["number"])]
        with patch.object(freeze, "is_frozen", return_value=False), patch.object(W.R.ghcache, "answer", return_value=None), \
             patch.object(startup, "_cache", side_effect=lambda: {"prs": [{"number": n, **p} for n, p in self.gh.prs.items()]}), \
             patch.object(provider_run, "refusal_watch"), patch.object(provider_run, "extra_ready", return_value=[]), \
             patch.object(W, "refresh_governor"), patch.object(W, "zero_lanes_tick"), patch.object(W, "note_all_refused"), \
             patch.object(W, "pass_decision", return_value=(False, "a pass is running")), \
             patch.object(W.R, "guard_refused", return_value=False), patch.object(W.R, "queue_holds", return_value=False), \
             patch.object(W.R, "pr_waits", side_effect=lambda n: asked.append(n) or False), \
             patch.object(W.R, "pass_now", side_effect=pick), patch.object(W.R, "after_pending", return_value=[]):
            W.check_lanes([])
            W.check_lanes([])
            self.assertEqual(asked, [10])
            self.gh.issues[10]["updatedAt"] = "t2"
            W.check_lanes([])
        self.assertEqual(asked, [10, 10])

    def test_reap_keeps_a_reopened_task(self):
        self.gh.issues = {9: {"state": "CLOSED"}}
        rows = [dict(name="run-9", address="tab-9", state="live")]
        killed = []
        def reap(now): return W.reap_tick(rows, now=now, hc=lambda *a, **k: killed.append(a) or (0, ""), say=lambda t: None, holder=0)
        W.closed_seen.clear()
        with patch.object(W, "log"):
            reap(1000.0)
            self.gh.issues[9]["state"] = "OPEN"
            self.assertEqual(reap(5000.0), [])
            self.assertEqual(reap(9000.0), [])
        self.assertEqual(killed, [])

    def test_reap_with_no_run_window_reads_nothing(self):
        W.reap_tick([dict(name="issue-3", address="tab-3", state="live")], now=1000.0, holder=0)
        self.assertEqual(self.gh.calls, [])

    def test_owner_order_asks_about_an_unchanged_card_once(self):
        import ghcache, merge_ok, owner_order, owner_q
        def cache(head): return {"open": [{"number": 7, "labels": [{"name": "owner-order"}], "createdAt": "2026-01-01T00:00:00Z", "updatedAt": "t1", "body": ""}],
                                 "prs": [{"number": 5, "state": "OPEN", "headRefName": "lane/7", "headRefOid": head, "body": "", "updatedAt": "t1"}]}
        asked, box = [], {"head": "a" * 40}
        with patch.object(ghcache, "view", side_effect=lambda: cache(box["head"])), patch.object(owner_q, "_state", return_value={"merge_ok": {f"5:{'a' * 40}": 1, f"5:{'b' * 40}": 1}}), \
             patch.object(merge_ok, "recorded", side_effect=lambda pr, head, cs=None: asked.append(head) or True), patch.object(W, "_allowed_or_none", return_value=2), patch.object(W, "_send_to"):
            W.owner_order_tick(); W.owner_order_tick()
            self.assertEqual(len(asked), 1)
            box["head"] = "b" * 40
            W.owner_order_tick()
        self.assertEqual(len(asked), 2)

    def test_owner_order_asks_about_an_unchanged_merge_once(self):
        import ghcache, owner_order
        stamp = {"at": "t1"}
        def cache(): return {"open": [{"number": 7, "labels": [{"name": "owner-order"}], "createdAt": "2026-01-01T00:00:00Z", "updatedAt": stamp["at"],
                                       "body": "Due: 2099-01-02 10:00"}], "prs": []}
        asked = []
        with patch.object(ghcache, "view", side_effect=cache), patch.object(W.R, "find_pr_merged", side_effect=lambda n, since=None: asked.append(n) or True), \
             patch.object(W, "_allowed_or_none", return_value=2), patch.object(W, "_send_to") as send:
            W.owner_order_tick(); W.owner_order_tick()
            self.assertEqual(asked, [7])
            stamp["at"] = "t2"
            W.owner_order_tick()
        self.assertEqual(asked, [7, 7])
        send.assert_not_called()

    def test_hand_send_sweep_reads_an_unchanged_task_once(self):
        import lane_count
        self.gh.issues = {41: {}}
        lane_count.note_send(W.R.RUNS, 41, 1000.0)
        read = []
        def comments(n): read.append(n); return []
        W._hs["at"] = 0.0
        W._hand_sweep(lane_count, now=1400.0, comments_of=comments)
        W._hand_sweep(lane_count, now=1800.0, comments_of=comments)
        self.assertEqual(read, [41])
        self.gh.issues[41]["updatedAt"] = "t2"
        W._hand_sweep(lane_count, now=2200.0, comments_of=comments)
        self.assertEqual(read, [41, 41])

    def test_fix_lock_sweep_reads_an_unchanged_task_once(self):
        import lane_count
        self.gh.issues = {42: {}}
        lock = Path(W.R.RUNS) / "fixlock" / "42-abc.json"
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text(json.dumps({"at": 1000.0, "started": True}), encoding="utf-8")
        self.addCleanup(lambda: lock.unlink(missing_ok=True))
        read = []
        def comments(n): read.append(n); return []
        W._fs["at"] = 0.0
        W._fix_lock_sweep(lane_count, now=1100.0, comments_of=comments)
        W._fix_lock_sweep(lane_count, now=1200.0, comments_of=comments)
        self.assertEqual(read, [42])
        self.gh.issues[42]["updatedAt"] = "t2"
        W._fix_lock_sweep(lane_count, now=1300.0, comments_of=comments)
        self.assertEqual(read, [42, 42])

    def test_lane_count_splits_unchanged_ready_work_once(self):
        import ghcache, health, lane_count
        box = {"at": "t1"}
        def cache(): return {"open": [{"number": 10, "labels": [{"name": "ready-for-agent"}], "updatedAt": box["at"]}], "prs": []}
        split, got = [], []
        def tick(now, issues, runs, log, alarm, ready_split=None, **kw): got.append(ready_split(issues))
        with patch.object(ghcache, "view", side_effect=cache), patch.object(ghcache, "freshness", return_value=("ok", 0)), patch.object(W.importlib, "reload", lambda m: m), \
             patch.object(lane_count, "tick", tick), patch.object(health, "ready_split", side_effect=lambda c, R=None: split.append(1) or {"startable": [10]}), \
             patch.object(W, "_hand_sweep"), patch.object(W, "_fix_lock_sweep"), patch.object(W.R, "core_held", return_value=0):
            W.lane_count_tick(); W.lane_count_tick()
            self.assertEqual(len(split), 1)
            box["at"] = "t2"
            W.lane_count_tick()
        self.assertEqual(len(split), 2)
        self.assertEqual(got, [{"startable": [10]}] * 3)

    def test_review_gap_does_not_reread_a_start_of_a_closed_pr_every_pass(self):
        self.gh.prs = {6: {"headRefOid": "ccc", "updatedAt": "t1", "isDraft": True}}      # PR 5 is closed: not in the open list
        pending = [{"pr": 5, "head": "aaa", "n": 10, "how": "gap", "since": "2026-01-01T00:00:00Z", "id": "x"}]
        def gh(*args, **kw):
            if args[:3] == ("pr", "view", "5"): self.gh.calls.append(args); return 0, json.dumps({"comments": [], "headRefOid": "aaa"})
            return self.gh(*args, **kw)
        with patch.object(hand_review, "pending", return_value=pending), patch.object(hand_review, "_too_old", return_value=False), \
             patch.object(W.R, "gh", gh), patch.object(W, "_pl_read", return_value=(0, "[]")), patch.object(W, "locked_issues", return_value=set()):
            self.gh.issues = {10: {}}
            for _ in range(2): W.review_gap_tick(ts=[], seen_path=Path(os.environ["RUNNER_RUNS"]) / "seen.json")
        self.assertEqual(len(self.gh.views("pr")), 1)


if __name__ == "__main__":
    unittest.main()
