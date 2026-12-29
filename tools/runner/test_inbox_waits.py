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
    return {"number": number, "body": body, "labels": list(labels), "state": "OPEN", "comments": [], **fields}


class InboxWaits(unittest.TestCase):
    def release(self, item, closure="CLOSED"):
        rows = {item["number"]: item, 9: {"state": closure}}
        edits = []
        AW.release_waits([item], rows.get, lambda *args: edits.append(args) or True,
                         {9}, now=1800000000)
        return edits

    def test_guard_refusal_in_live_comments_is_recorded_before_release(self):
        from trust import BOTS

        # Exact guard excerpts from the #6061 and #6041 comments cited in review.
        for n, note in (
            (6061, "the command guard blocks writing its test (#5311)"),
            (6041, "the command guard (#800) refused writing the required test file tools/test_merge.py"),
            (6041, "The command guard (rule #800) refused tools/test_merge.py"),
        ):
            with self.subTest(issue=n):
                cached = issue(n, "Blocked by: #9")
                live = {n: {**cached, "comments": [{"author": {"login": BOTS[0]}, "body": note}]},
                        9: {"state": "CLOSED"}}
                edits = []
                released = AW.release_waits([cached], live.get, lambda *args: edits.append(args) or True,
                                            {9}, now=1800000000)
                self.assertEqual(released, [])
                self.assertEqual(len(edits), 1)
                number, add, remove, body = edits[0]
                self.assertEqual((number, add, remove), (n, [], []))
                self.assertIn("Blocked by: #9", body)
                self.assertIn("\nHold:", body)
                self.assertIn("until", body)

    def test_6041_hold_names_the_guard_fix_as_its_end(self):
        from trust import BOTS

        # The two full #6041 comments that held it before the 29 Dec 07:47 release.
        decision = ("Orchestrator decision: wait, no split and no other way of writing the test file. The command guard "
                    "(rule #800) refused tools/test_merge.py (false stop #5787, fixed with #5449). The design in the "
                    "worker's comment above is kept. Until then every hand merge is preceded by a check of the review "
                    "VERDICT and TEST: PASS for that head.")
        planner = """Planner (#3674): why the two runs did not finish, and what changed. No code was changed.

**Why:** the task is small enough and the design is ready; no split is needed. Run 1 was stopped by the command guard while writing the new test file (false stop, recorded on #5787). Run 2 was started by the observer timer while the orchestrator's decision to wait still held, so it stopped before any edit.

**The blocker line did not hold it:** #5449 is open (reopened 24 Dec; the last run's comment says closed). The most likely reason for the restart is the runner rule that a blocker whose PR waits for the owner (PR 5850) does not hold its child. I read that rule in the code but could not see the runner's own state files from here.

**Changed:**
- `Blocked by` is now #5449 and #5787. #5787 has no PR waiting for the owner, so it holds this task until the false stop itself is fixed. This keeps the orchestrator's decision of 25 Dec.
- The Acceptance list is now five short points with their tests, plus the build place and what is out of scope.
- Labels: blocked and hand removed, ready-for-agent added (manual was not set). It starts by itself when both blockers close.

**Still true until then:** before every hand merge, check the review VERDICT and TEST: PASS for that head.

**For whoever fixes #5787:** by reading, the #5449 script alone does not cover the form that stopped run 1 (a heredoc written with `cat` to a `.py` file and run in the same command); it allows only `.md` and `.txt` there.

RESULT: DONE re-specced: smaller Acceptance list, blockers corrected to #5449 and #5787, labels set to ready-for-agent; it waits for the guard fix
"""
        for notes in ([decision], [planner], [decision, planner]):
            with self.subTest(notes=len(notes), first=notes[0][:20]):
                task = issue(6041, "Blocked by: #9", comments=[
                    {"author": {"login": BOTS[0]}, "createdAt": f"2026-12-2{5 + at}T00:00:00Z", "body": note}
                    for at, note in enumerate(notes)
                ])
                self.assertEqual(self.release(task),
                                 [(6041, [], [], "Blocked by: #9\n\nHold: until the guard fix is live.")])

    def test_comment_migration_preserves_explicit_end_conditions(self):
        from trust import BOTS

        for note, expected in (
            ("Hold: PR 6414 waits for a free worker slot for a fix round",
             "PR 6414 waits for a free worker slot for a fix round"),
            ("Parked until a worker is free", "Parked until a worker is free"),
            ("Waits for: the permission check", "Waits for: the permission check"),
            ("The command guard blocks the step until the check passes. Unrelated text.",
             "until the check passes."),
        ):
            with self.subTest(note=note):
                task = issue(1, "Blocked by: #9", comments=[{"author": {"login": BOTS[0]}, "body": note}])
                self.assertEqual(self.release(task), [(1, [], [], f"Blocked by: #9\n\nHold: {expected}")])

    def test_non_holds_and_superseded_guard_refusals_release(self):
        from trust import BOTS

        for notes in (
            ["The guard refused nothing in this session"],
            ["the GitHub budget guard refused reads"],
            ["#5787 has no PR waiting for the owner, so it holds this task until the false stop itself is fixed"],
            ["The command guard refused the step.", "Runner: started"],
            ["The command guard refused the step.", "RESULT: DONE"],
        ):
            with self.subTest(notes=notes):
                task = issue(1, "Blocked by: #9", comments=[
                    {"author": {"login": BOTS[0]}, "body": note} for note in notes
                ])
                self.assertEqual(self.release(task), [(1, ["ready-for-agent"], ["blocked"], "")])

    def test_comment_migration_is_bounded_without_releasing_remaining_tasks(self):
        from trust import BOTS

        tasks = [issue(n, "Blocked by: #9", comments=[
            {"author": {"login": BOTS[0]}, "body": "The command guard blocks the step."}
        ]) for n in range(10, 10 + AW.EDITS_MAX + 1)]
        rows = {task["number"]: task for task in tasks}
        rows[9] = {"state": "CLOSED"}
        edits = []
        self.assertEqual(AW.release_waits(tasks, rows.get, lambda *args: edits.append(args) or True,
                                          {9}, 1800000000), [])
        self.assertEqual(len(edits), AW.EDITS_MAX)
        self.assertTrue(all(not add and not remove and "Hold:" in body for _, add, remove, body in edits))

    def test_old_guard_refusal_does_not_hide_a_file_wait(self):
        from trust import BOTS

        running = issue(1, "Files: tools/a.py", ("in-progress",))
        task = issue(2, "Files: tools/a.py", ("ready-for-agent",), comments=[
            {"author": {"login": BOTS[0]}, "body": note}
            for note in ("The command guard blocks the step.", "Runner: started")
        ])
        edits = []
        AW.tick([running, task], {2: task}.get, lambda *args: edits.append(args) or True)
        self.assertEqual(edits[0][:3], (2, ["auto-wait", "blocked"], ["ready-for-agent"]))
        self.assertIn("Waits for #1: same file tools/a.py (auto)", edits[0][3])

    def test_unreadable_live_comments_keep_both_kinds_of_wait(self):
        cached = issue(1, "Blocked by: #9", ("blocked", AW.MARK))
        for comments in ({}, {"comments": None}, {"comments": [None]},
                         {"comments": [], "comments_cut": True},
                         {"comments": [], "comments_refused": True}):
            with self.subTest(comments=comments):
                current = {**cached, **comments}
                if not comments:
                    current.pop("comments")
                live = {1: current, 9: {"state": "CLOSED"}}
                self.assertEqual(AW.release_waits([cached], live.get, self.fail, {9}, now=1800000000), [])
                self.assertEqual(AW.tick([cached], live.get, self.fail), [])

    def test_comment_holds_without_a_due_dependency_go_to_inbox(self):
        from trust import BOTS

        for topic, end in (
            ("permission", "permission is granted"),
            ("money", "spending approval is recorded"),
            ("privacy", "privacy requirement is resolved"),
            ("owner", "owner provides the required decision or action"),
        ):
            with self.subTest(topic=topic):
                task = issue(1, "Blocked by: #8", comments=[
                    {"author": {"login": BOTS[0]}, "body": f"The {topic} hold is in force."},
                    {"author": {"login": BOTS[0]}, "body": "The dependency is being worked on."},
                ])
                state, sent, edits = {"comment_review": {}}, [], []
                AW.release_waits([task], {1: task}.get, lambda *args: edits.append(args) or True,
                                 (), 1800000000,
                                 judge=lambda n: state["comment_review"].update({str(n): True}))
                self.assertIn(f"Hold: until the required {end}" if topic in ("permission", "money")
                              else f"Hold: until the {end}", edits[0][3])
                groom.inbox_waits(1800000000, [task], state, sent.append, lambda line: None)
                self.assertTrue(any("#6501" in msg and "#1" in msg for msg in sent))
                self.assertEqual(state["comment_review"], {})
                task["body"] = edits[0][3]
                AW.release_waits([task], {1: task}.get, self.fail, (), 1800000060)

    def test_untrusted_and_non_hold_comments_do_not_stop_release(self):
        from trust import BOTS

        task = issue(1, "Blocked by: #9", comments=[
            {"author": {"login": "outside-contributor"}, "body": "The guard refused the step."},
            {"author": {"login": BOTS[0]}, "body": "The permission screen looks good."},
        ])
        self.assertEqual(self.release(task), [(1, ["ready-for-agent"], ["blocked"], "")])

    def test_inbox_can_clear_a_comment_hold(self):
        from trust import BOTS

        author = {"login": BOTS[0]}
        task = issue(1, "Blocked by: #9", comments=[
            {"author": author, "body": "The command guard refused the step."},
            {"author": author, "body": "Hold cleared: the guard now accepts the step."},
        ])
        self.assertEqual(self.release(task), [(1, ["ready-for-agent"], ["blocked"], "")])

    def test_daily_line_counts_recent_releases_and_reholds(self):
        now = 1800000000
        state = {"releases": {"1": {"at": now - 60, "reheld": False},
                              "2": {"at": now - 120, "reheld": False},
                              "3": {"at": now - 86401, "reheld": True}}}
        tasks = [issue(1, "Hold: check main CI", updatedAt="2027-01-15T08:00:00Z"),
                 issue(2, labels=("ready-for-agent",))]
        groom.observe_wait_reholds(now, tasks, state)
        lines = []
        groom.inbox_waits(now, tasks, state, lambda msg: None, lines.append)
        self.assertIn("released 2 in 24h, re-held 1", lines[-1])

    def test_dependency_only_labels_go_with_the_last_blocker(self):
        for label in ("hand", "manual", "needs-orchestrator"):
            item = issue(1, "Blocked by: #9", ("blocked", label))
            self.assertEqual(self.release(item), [(1, ["ready-for-agent"], ["blocked", label], "")])
            self.assertEqual(self.release(item, "OPEN"), [])
        self.assertEqual(self.release(issue(1, "Blocked by: #8, #9")), [])

    def test_each_independent_hold_survives(self):
        for reason in ("start guard", "permission", "money", "privacy", "owner approval"):
            with self.subTest(reason=reason):
                self.assertEqual(self.release(issue(1, "Blocked by: #9\nHold: " + reason)), [])

    def test_each_hold_on_the_blocked_by_line_survives(self):
        for reason in ("start guard", "permission", "money", "privacy", "owner approval"):
            for body in (f"Blocked by: #9 and {reason}", f"Blocked by: #9, {reason}", f"Blocked by: {reason}, #9",
                         f"Blocked by: #9 ({reason})", f"Blocked by: #9\nBlocked by: {reason}"):
                with self.subTest(body=body):
                    self.assertEqual(self.release(issue(1, body)), [])
                    marked = issue(1, body + "\n\nWaits for #9 (auto)", ("blocked", AW.MARK))
                    self.assertEqual(self.release(marked), [])
                    self.assertEqual(AW.tick([marked], {1: marked}.get, self.fail), [])

    def test_each_hold_on_the_due_line_survives_and_goes_to_the_inbox(self):
        now = 1800000000
        for reason in ("needs a guard change: supervised session", "needs a permission", "costs money",
                       "privacy: a new log", "needs the owner's approval"):
            for label in ("manual", "hand", "needs-orchestrator"):
                for due in (f"Due: 2020-01-01 10:00 (orchestrator: {reason})", f"**Due: 2020-01-01 10:00** {reason}",
                            f"Due: 2020-01-01 10:00\nDue: 2020-01-02 10:00 {reason}"):
                    with self.subTest(label=label, due=due):
                        item = issue(1, f"Blocked by: #9\n{due}", ("blocked", label))
                        self.assertEqual(self.release(item), [])
                        sent, state = [], {}
                        groom.inbox_waits(now, [item], state, sent.append, lambda line: None)
                        groom.inbox_waits(now + 60, [item], state, sent.append, lambda line: None)
                        self.assertEqual(len([t for t in sent if "#1" in t and "Due line" in t]), 1)

    def test_the_due_line_is_judged_only_when_the_wait_is_over(self):
        def sent_for(*items):
            sent = []
            groom.inbox_waits(1800000000, list(items), {}, sent.append, lambda line: None)
            return [t for t in sent if "Due line" in t]

        text = "(orchestrator: needs the owner's approval)"
        held = ("blocked", "manual")
        self.assertEqual(sent_for(issue(1, f"Blocked by: #9\nDue: 2099-01-01 10:00 {text}", held)), [])
        self.assertEqual(sent_for(issue(1, f"Blocked by: #9\nDue: 2020-01-01 10:00 {text}", held), issue(9, labels=())), [])
        self.assertEqual(sent_for(issue(1, f"Blocked by: #9\nDue: 2020-01-01 10:00 {text}\nHold: owner approval", held)), [])

    def test_a_due_line_with_only_a_time_still_releases_a_hold_label(self):
        for label in ("manual", "hand", "needs-orchestrator"):
            for due in ("Due: 2020-01-01 10:00", "**Due: 2020-01-01 10:00**"):
                with self.subTest(label=label, due=due):
                    self.assertEqual(self.release(issue(1, f"Blocked by: #9\n{due}", ("blocked", label))),
                                     [(1, ["ready-for-agent"], ["blocked", label], due)])

    def test_plain_references_on_the_blocked_by_line_release(self):
        for body in ("Blocked by: #9", "- Blocked by #9, #9.", "Blocked by: #9 and #9"):
            with self.subTest(body=body):
                self.assertEqual(self.release(issue(1, body)), [(1, ["ready-for-agent"], ["blocked"], "")])
        marked = issue(1, "Blocked by: #9\n\nWaits for #9 (auto)", ("blocked", AW.MARK))
        self.assertEqual(AW.tick([marked], {1: marked}.get, lambda *change: True), [1])

    def test_problem_text_does_not_hold_a_dependency(self):
        for topic in ("guard", "settings", "login", "permission", "money", "security", "privacy"):
            with self.subTest(topic=topic):
                problem = f"Problem: The {topic} screen is slow."
                self.assertEqual(self.release(issue(1, f"{problem}\nBlocked by: #9")),
                                 [(1, ["ready-for-agent"], ["blocked"], problem)])

    def test_both_dependency_and_due_date_must_end(self):
        for date, released in (("2020-01-01", True), ("2099-01-01", False)):
            item = issue(1, f"Blocked by: #9\nDue: {date} 10:00")
            self.assertEqual(bool(self.release(item)), released)
            self.assertEqual(self.release(item, "OPEN"), [])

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

    def test_merged_task_with_a_due_line_and_a_live_point_releases_the_plain_edge(self):
        """The body shape of #5281: no `Waits for:` line and no runner note, only `Due:`."""
        from trust import OWNER

        author = {"login": OWNER}
        live_point = "- [ ] LIVE: conflicts in the 7 days after the merge are posted here"
        due_line = "\n\nDue: 2027-01-03 16:00"
        merged = [{"state": "MERGED", "headRefName": "lane/9", "mergedAt": "2026-12-27T14:08:06Z"}]
        reopened_pr = merged + [{"state": "OPEN", "headRefName": "lane/9"}]
        cases = (
            ("merged", live_point + due_line, merged, True),
            ("not merged", live_point + due_line, [], False),
            ("another PR is open", live_point + due_line, reopened_pr, False),
            ("no date", live_point, merged, False),
            ("no live point", "- [ ] the list is sorted" + due_line, merged, False),
            ("live point done", live_point.replace("[ ]", "[x]") + due_line, merged, False),
            ("dependents need it", live_point + due_line + "\nBlock dependents: the numbers decide", merged, False),
        )
        for name, body, prs, released in cases:
            with self.subTest(name):
                blocker = issue(9, "## Acceptance\n- [ ] one file per script\n" + body, ("ready-for-agent",), author=author)
                rows, active = BH.with_readings({"open": [blocker, issue(1, "Blocked by: #9")], "prs": prs})
                by = {i["number"]: i for i in rows}
                self.assertEqual(BH.live_edges(by)[1], [] if released else [9])
                edits = []
                AW.release_waits(rows, by.get, lambda *change: edits.append(change) or True,
                                 (), now=1798500000, prs=active)
                self.assertEqual(edits, [(1, ["ready-for-agent"], ["blocked"], "")] if released else [])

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
        for mins in (0, 9):
            WF.stock_tick(now + mins * 60, 3, 2, st, sent.append)
        self.assertEqual(sent, [])
        for mins in (10, 11):
            WF.stock_tick(now + mins * 60, 3, 2, st, sent.append)
        self.assertEqual(len(sent), 1)
        msg = sent[0]
        self.assertLess(msg.index("owner"), msg.index("waits"))
        self.assertLess(msg.index("waits"), msg.index("/batch"))
        self.assertNotIn("so the value gate applies", msg)      # #6534: no longer sends the inbox into the cap
        self.assertIn("daily cap does not park", msg)
        self.assertIn("Check date", msg)
        self.assertIn("ready-for-agent", msg)
        self.assertIn("floor 5", msg)
        self.assertIn("10+ minutes", msg)
        self.assertIn("tools/file.py", msg)
        self.assertIn("agent-created", msg)
        WF.stock_tick(now + 45 * 60, 5, 2, st, sent.append)
        WF.stock_tick(now + 60 * 60, 4, 2, st, sent.append)
        WF.stock_tick(now + 69 * 60, 4, 2, st, sent.append)
        self.assertEqual(len(sent), 1)
        WF.stock_tick(now + 70 * 60, 4, 2, st, sent.append)
        self.assertEqual(len(sent), 2)



class WatchdogWiring(unittest.TestCase):
    def test_closed_blocker_releases_reopened_task_and_resets_retries(self):
        import json
        from unittest.mock import patch
        import loops
        import startup
        import stuck_wire
        import watchdog as W

        author = {"login": W.R.trust.OWNER}
        task = issue(1, "Problem: Fix the command guard.\nBlocked by: #9", author=author,
                     comments=[{"author": author, "createdAt": "2026-12-01T11:00:00Z",
                                "body": "The issue stays open: post LIVE: <what was read, date>."}])
        missing = issue(2, author=author)
        held = issue(3, "Blocked by: #9", author=author)
        held_live = {**held, "comments": [{"author": author, "body": "The command guard refused the step."}]}
        cache = {"open_complete": True, "open": [task, missing, held], "prs": [
            {"state": "MERGED", "headRefName": "lane/1", "mergedAt": "2026-12-01T10:00:00Z"}
        ]}
        calls, bodies = [], {}

        def github(*args):
            calls.append(args)
            if args[:2] == ("issue", "view"):
                return 0, json.dumps({"1": task, "3": held_live}.get(args[2], {"state": "CLOSED"}))
            if args[:2] == ("issue", "edit") and "--body-file" in args:
                from pathlib import Path
                bodies[args[2]] = Path(args[args.index("--body-file") + 1]).read_text(encoding="utf-8")
            return 0, ""

        with (patch.object(startup, "_cache", return_value=cache),
              patch.object(stuck_wire, "cards_now", return_value=set()),
              patch.object(W.R, "DRY", False), patch.object(W.R, "gh", side_effect=github),
              patch.object(W, "tree_pass"), patch.object(W.OQ, "open_list", return_value=[]),
              patch.object(W, "_send_to") as send, patch.object(loops, "retry_stopped", return_value=True),
              patch.object(loops, "mark_decided") as reset):
            W.blockers_tick()
        self.assertTrue(any(c[:3] == ("issue", "edit", "1") and "ready-for-agent" in c for c in calls))
        reset.assert_called_once_with(1, runs=W.R.RUNS, event="unblocked")
        state = json.loads((W.R.RUNS / "inbox_waits.json").read_text(encoding="utf-8"))
        self.assertEqual(set(state["releases"]), {"1"})
        self.assertIn("released 1 in 24h, re-held 0", state["report"])
        self.assertIn("Hold: until the inbox verifies that the guard allows the refused step.", bodies["3"])
        self.assertFalse(any(c[:3] == ("issue", "edit", "3") and "--remove-label" in c for c in calls))
        self.assertTrue(any(c.args[0] == "inbox" and "#6501" in c.args[1] and "#3" in c.args[1]
                            for c in send.call_args_list))
        self.assertTrue(any(c.args[0] == "inbox" and "#2" in c.args[1] for c in send.call_args_list))

    def test_stock_watchdog_promotes_parked_entries_then_tells_the_inbox_after_ten_minutes(self):
        from unittest.mock import patch
        import importlib
        import json
        import ghcache
        import progress_alarm
        import watchdog as W

        now = 1800000000
        (W.R.RUNS / "governor.json").write_text("{}", encoding="utf-8")
        with (patch.object(W.R, "DRY", False), patch.object(W.R, "governor_now", return_value={"lanes": 2}),
              patch.object(W.R.budget_zero, "held", return_value=False),
              patch.object(progress_alarm, "startable_count", return_value=3) as count,
              patch.object(ghcache, "view", side_effect=lambda: {"ts": W._wfill["last"], "open_complete": True, "open": [], "prs": []}),
              patch.dict(W._wfill, last=0), patch.object(W, "_send_to") as send, patch.object(W.time, "time") as clock,
              patch.object(importlib, "reload", side_effect=lambda m: m), patch.object(WF, "promote") as promote):
            clock.return_value = now
            W.week_fill_tick()
            send.assert_not_called()
            clock.return_value = now + 600
            W.week_fill_tick()
        self.assertEqual(count.call_count, 2)
        send.assert_called_once()
        self.assertEqual(send.call_args.args[0], "inbox")
        self.assertIn("floor 5", send.call_args.args[1])
        promote.assert_called()
        saved = json.loads((W.R.RUNS / "week_fill.json").read_text(encoding="utf-8"))["stock"]
        self.assertEqual((saved["startable"], saved["allowed"], saved["ts"]), (3, 2, now + 600))

if __name__ == "__main__":
    unittest.main()
