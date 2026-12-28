"""Inbox wait transitions through the live read/edit and delivery boundaries."""
import os
import tempfile
import unittest

os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="inbox-waits-")

import auto_wait as AW
import blocker_hygiene as BH
import groom
import week_fill as WF


def issue(number, body="", labels=("blocked",), **fields):
    return {"number": number, "body": body, "labels": list(labels), "state": "OPEN", **fields}


class InboxWaits(unittest.TestCase):
    def release(self, item, closure="CLOSED"):
        rows = {item["number"]: item, 9: {"state": closure}}
        edits = []
        AW.release_waits([item], rows.get, lambda *args: edits.append(args) or True,
                         {9}, now=1800000000)
        return edits

    def test_dependency_only_labels_go_with_the_last_blocker(self):
        for label in ("hand", "manual", "needs-orchestrator"):
            item = issue(1, "Blocked by: #9", ("blocked", label))
            self.assertEqual(self.release(item), [(1, ["ready-for-agent"], ["blocked", label], "")])
            self.assertEqual(self.release(item, "OPEN"), [])
        self.assertEqual(self.release(issue(1, "Blocked by: #8, #9")), [])

    def test_each_independent_hold_survives(self):
        for reason in ("start guard", "permission", "money", "privacy", "owner approval"):
            with self.subTest(reason=reason):
                self.assertEqual(self.release(issue(1, "Blocked by: #9", title=reason)), [])
                self.assertEqual(self.release(issue(1, "Blocked by: #9\nHold: " + reason)), [])

    def test_reading_does_not_block_unless_required(self):
        reading = issue(9, "Waits for: live reading", reading_only=True)
        items = [reading, issue(1, "Blocked by: #9"), issue(2, "Blocked by: #9 because the reading is required")]
        self.assertEqual(BH.live_edges({i["number"]: i for i in items}), {9: [], 1: [], 2: [9]})

    def test_merge_and_live_proof_note_release_the_plain_edge(self):
        from trust import OWNER

        author = {"login": OWNER}
        reading = issue(9, labels=("blocked", "needs-orchestrator"), author=author,
                        updatedAt="2026-12-28T15:00:00Z", comments=[
                            {"author": author, "createdAt": "2026-12-28T15:00:00Z",
                             "body": "The issue stays open: post LIVE: <what was read, date>."}
                        ])
        plain = issue(1, "Blocked by: #9", ("blocked", "needs-orchestrator"))
        explicit = issue(2, "Blocked by: #9 because the result is required")
        rows, prs = BH.with_readings({"open": [reading, plain, explicit], "prs": [
            {"state": "MERGED", "headRefName": "lane/9", "mergedAt": "2026-12-28T14:00:00Z"}
        ]})
        live = {i["number"]: i for i in rows}
        edits = []
        AW.release_waits(rows, live.get, lambda *change: edits.append(change) or True,
                         (), now=1800000000, prs=prs)
        self.assertEqual(edits, [(1, ["ready-for-agent"], ["blocked", "needs-orchestrator"], "")])

    def test_live_holds_can_arrive_after_the_snapshot(self):
        item = issue(1, "Blocked by: #9", ("blocked", "manual"))
        rows = {1: {**item, "body": item["body"] + "\nHold: waiting for permission"}, 9: {"state": "CLOSED"}}
        self.assertEqual(AW.release_waits([item], rows.get, self.fail, {9}, now=1800000000), [])
        rows[1] = item
        self.assertEqual(AW.release_waits([item], rows.get, self.fail, {9}, now=1800000000, cards={1}), [])
        self.assertEqual(AW.release_waits([item], rows.get, self.fail, {9}, now=1800000000,
                                          guarded=lambda n: n == 1), [])

    def test_due_wait_ends(self):
        self.assertEqual(self.release(issue(1, "Due: 2020-01-01 10:00")),
                         [(1, ["ready-for-agent"], ["blocked"], "Due: 2020-01-01 10:00")])

    def test_inbox_gets_missing_reason_and_daily_ages(self):
        now = 1800000000
        items = [issue(1), issue(2, "Hold: check main CI")]
        sent, lines, state = [], [], {}
        groom.inbox_waits(now, items, state, sent.append, lines.append)
        self.assertIn("#1", sent[0])
        self.assertIn("release", sent[0])
        self.assertNotIn("#2", sent[0])
        items[0]["body"] = "Hold: check deployment"
        groom.inbox_waits(now + 25 * 3600, items, state, sent.append, lines.append)
        self.assertIn("#1", sent[-1])
        self.assertIn("#2", sent[-1])
        self.assertIn("2", lines[-1])
        self.assertIn("oldest 25h", lines[-1])

    def test_inbox_retries_a_failed_missing_reason_delivery(self):
        now = 1800000000
        items, sent, st = [issue(1)], [], {}

        def unavailable(text):
            raise OSError("inbox tab was unavailable")

        with self.assertRaises(OSError):
            groom.inbox_waits(now, items, st, unavailable)
        groom.inbox_waits(now + 60, items, st, sent.append)
        groom.inbox_waits(now + 120, items, st, sent.append)
        self.assertEqual(len(sent), 1)
        self.assertIn("#1", sent[0])

    def test_stock_refills_even_when_forecast_is_on_target(self):
        sent, st = [], {}
        now = 1800000000
        for mins in (0, 29, 30, 31):
            WF.stock_tick(now + mins * 60, 3, 2, st, sent.append)
        self.assertEqual(len(sent), 1)
        msg = sent[0]
        self.assertLess(msg.index("owner"), msg.index("waits"))
        self.assertLess(msg.index("waits"), msg.index("/batch"))
        self.assertIn("value gate", msg)
        self.assertIn("4", msg)
        self.assertIn("tools/file.py", msg)
        self.assertIn("agent-created", msg)
        WF.stock_tick(now + 45 * 60, 4, 2, st, sent.append)
        WF.stock_tick(now + 90 * 60, 3, 2, st, sent.append)
        WF.stock_tick(now + 119 * 60, 3, 2, st, sent.append)
        self.assertEqual(len(sent), 1)
        WF.stock_tick(now + 120 * 60, 3, 2, st, sent.append)
        self.assertEqual(len(sent), 2)


if __name__ == "__main__":
    unittest.main()
