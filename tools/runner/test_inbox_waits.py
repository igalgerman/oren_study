"""Inbox wait transitions through the live read/edit and delivery boundaries."""
import json
import os
import tempfile
import unittest

os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="inbox-waits-")

import auto_wait as AW
import blocker_hygiene as BH
import groom
import week_fill as WF
from due import due_of


def issue(number, body="", labels=("blocked",), **fields):
    return {"number": number, "body": body, "labels": list(labels), "state": "OPEN", "comments": [], **fields}


class InboxWaits(unittest.TestCase):
    def release(self, item, closure="CLOSED"):
        rows = {item["number"]: item, 9: {"state": closure}}
        edits = []
        AW.release_waits([item], rows.get, lambda *args: edits.append(args) or True,
                         {9}, now=1800000000)
        return edits

    def test_release_and_merge_cut_off_old_comment_evidence(self):
        from trust import BOTS

        author = {"login": BOTS[0]}
        for n, day, note in (
            (5376, 23, "Waits for: the command guard fix"),
            (4884, 21, "Hold: until the guard fix is live"),
        ):
            with self.subTest(issue=n):
                task = issue(n, labels=("ready-for-agent",), comments=[
                    {"author": author, "createdAt": f"2026-12-{day}T08:00:00Z", "body": note},
                ])
                for release in ("Hold released:", "Hold cleared:"):
                    released = {**task, "comments": task["comments"] + [
                        {"author": author, "createdAt": "2026-12-29T08:00:00Z", "body": release},
                    ]}
                    self.assertEqual(self.release(released), [])
                rows, _ = BH.with_readings({"open": [task], "prs": [
                    {"state": "MERGED", "headRefName": f"lane/{n}", "mergedAt": "2026-12-29T08:00:00Z"},
                ]})
                self.assertEqual(self.release(rows[0]), [])

    def test_evidence_must_follow_both_release_and_latest_merge(self):
        from trust import BOTS

        author = {"login": BOTS[0]}
        for release_hour, merge_hour in ((8, 10), (10, 8)):
            with self.subTest(release=release_hour, merge=merge_hour):
                task = issue(1, labels=("ready-for-agent",), comments=[
                    {"author": author, "createdAt": "2026-12-29T09:00:00Z",
                     "body": "Hold: until the owner approves the renewal charge."},
                    {"author": author, "createdAt": f"2026-12-29T{release_hour:02}:00:00Z",
                     "body": "Hold released: prior wait ended"},
                ])
                rows, _ = BH.with_readings({"open": [task], "prs": [
                    {"state": "MERGED", "headRefName": "lane/1",
                     "mergedAt": f"2026-12-29T{merge_hour:02}:00:00Z"},
                    {"state": "MERGED", "headRefName": "lane/1", "mergedAt": "2026-12-29T07:00:00Z"},
                ]})
                edits = []
                edit = lambda *args: edits.append(args) or True
                AW.release_waits(rows, {1: task}.get, edit, (), 1800000000)
                self.assertEqual(edits, [])
                task["comments"] = task["comments"] + [
                    {"author": author, "createdAt": "2026-12-29T11:00:00Z",
                     "body": "Hold: until the check passes."},
                ]
                AW.release_waits(rows, {1: task}.get, edit, (), 1800000000)
                self.assertEqual(edits, [])  # A noncandidate is discovered on the next snapshot.
                AW.release_waits([{**rows[0], "comments": task["comments"]}],
                                 {1: task}.get, edit, (), 1800000000)
                self.assertEqual(edits, [(1, [], [], "Hold: until the check passes.")])

    def test_same_second_and_quoted_release_do_not_hide_a_hold(self):
        from trust import BOTS

        author = {"login": BOTS[0]}
        for release, at in (
            ("Hold released: the old wait ended.", "2026-12-29T08:00:00Z"),
            ("> Hold released: the old wait ended.", "2026-12-29T09:00:00Z"),
        ):
            with self.subTest(release=release):
                task = issue(1, labels=("ready-for-agent",), comments=[
                    {"author": author, "createdAt": "2026-12-29T08:00:00Z", "body": "Hold: until the check passes."},
                    {"author": author, "createdAt": at, "body": release},
                ])
                self.assertEqual(self.release(task), [(1, [], [], "Hold: until the check passes.")])

    def test_unreadable_cutoff_prevents_release(self):
        from trust import BOTS

        task = issue(1, "Blocked by: #9", comments=[
            {"author": {"login": BOTS[0]}, "body": "Hold cleared: the fix is live"},
        ])
        self.assertEqual(self.release(task), [])
        rows, _ = BH.with_readings({"open": [{**task, "comments": []}], "prs": [
            {"state": "MERGED", "headRefName": "lane/1", "mergedAt": "unreadable"},
        ]})
        self.assertEqual(self.release(rows[0]), [])

    def test_pass_release_cutoff_applies_to_cached_and_live_evidence(self):
        from trust import BOTS

        task = issue(5376, labels=("ready-for-agent",), last_release=1798531200, comments=[
            {"author": {"login": BOTS[0]}, "createdAt": "2026-12-23T08:00:00Z",
             "body": "Waits for: the command guard fix"},
        ])
        live = {k: v for k, v in task.items() if k != "last_release"}
        self.assertEqual(AW.release_waits([task], {5376: live}.get, self.fail, (), 1800000000), [])
        task["last_release"] = None
        self.assertEqual(AW.tick([{**task, "labels": ["blocked", AW.MARK]}],
                                 {5376: {**live, "labels": ["blocked", AW.MARK]}}.get, self.fail), [])

    def test_report_of_another_tasks_guard_block_does_not_hold_this_task(self):
        from trust import BOTS

        for note in (
            "Live case, ...: the inbox pass released #6061 although an orchestrator hold ... "
            "was still in force (the command guard block on point 1) ...\n\n"
            "a label hold that a role set next to a guard block is not released unless its end is written",
            "For #6041, the command guard refused tools/test_merge.py.",
            "The command guard blocked task #6041.",
            "#6041: the command guard refused the test file. #6445 can proceed.",
        ):
            with self.subTest(note=note):
                task = issue(6445, "Blocked by: #9", comments=[
                    {"author": {"login": BOTS[0]}, "body": note, "createdAt": "2026-12-29T05:49:53Z"},
                ])
                self.assertEqual(self.release(task), [(6445, ["ready-for-agent"], ["blocked"], "")])

    def test_guard_references_preserve_current_holds(self):
        from trust import BOTS

        for n, note, end in (
            (1, "#6500 is done; this task waits for the owner decision on the charge.",
             "#6500 is done; this task waits for the owner decision on the charge."),
            (1, "#5787 is still open, so this task waits for the guard fix.", "until the guard fix is live."),
            (1, "On #6239 the command guard blocked the step for this task.", None),
            (1, "The command guard refused #5787 again, so this task cannot go on.", None),
            (6041, "RESULT: STUCK the command guard (#800) refused writing the required test file tools/test_merge.py "
                   "(known false positive: #5787, waits for #5449); ...", None),
            (6061, "The command guard refused tools/test_merge.py (issue #4493).", None),
            (6061, "The command guard refused task #6061, same as task #6041.", None),
            (6061, "The command guard refused task #6041, same as task #6061.", None),
            (6061, "Orchestrator decision (26 Dec): split. Points 2-4 go on in PR 6239 (review now). Point 1 "
                   "(hand-run merge sweep) stays open here for a supervised session: the command guard block is "
                   "final, no other route. The proposed fix is in the PR's 'Not done' section.", None),
            (1, "The step was refused by the command guard #800.", None),
            (1, "RESULT: STUCK blocked by the guard #5787 (false stop), nothing built", "until the guard fix is live."),
            (6061, "Hold: the command guard blocks the step until issue #6500 is merged.",
             "the command guard blocks the step until issue #6500 is merged."),
            (6061, "Hold released: the old wait ended.\nHold: until the owner approves the renewal charge.",
             "until the owner approves the renewal charge."),
        ):
            with self.subTest(note=note):
                task = issue(n, "Blocked by: #9", last_merge=1798066800, last_release=1798153200,
                             comments=[{"author": {"login": BOTS[0]}, "body": note,
                                        "createdAt": "2026-12-25T20:56:47Z"}])
                edits, judged = [], []
                released = AW.release_waits([task], {n: task, 9: {"state": "CLOSED"}}.get,
                                            lambda *args: edits.append(args) or True, {9}, 1800000000,
                                            judge=lambda n, _: judged.append(n))
                self.assertEqual(released, [])
                self.assertEqual(judged, [n])
                self.assertEqual(edits, [(n, [], [], f"Blocked by: #9\n\nHold: {end}")] if end else [])

    def test_comment_review_retry_is_limited_to_once_an_hour(self):
        task = issue(1, "Blocked by: #9")
        state, sent = {}, []
        for minutes in (0, 1, 2, 3, 59, 60):
            state["comment_review"] = {"1": True}
            groom.inbox_waits(1800000000 + minutes * 60, [task], state, sent.append, lambda _: None)
            self.assertEqual(len([s for s in sent if "#6501" in s]), 1 if minutes < 60 else 2)

    def test_unclear_hold_goes_to_inbox_without_a_generic_body_line(self):
        from trust import BOTS

        for note in ("The command guard refused the step.", "The permission hold is in force.", "Hold: guard"):
            with self.subTest(note=note):
                task = issue(1, "Blocked by: #9", comments=[
                    {"author": {"login": BOTS[0]}, "body": note},
                ])
                judged = []
                self.assertEqual(AW.release_waits([task], {1: task, 9: {"state": "CLOSED"}}.get,
                                                  self.fail, {9}, 1800000000, judge=lambda n, _: judged.append(n)), [])
                self.assertEqual(judged, [1])

    def test_guard_refusal_in_live_comments_goes_to_inbox_without_an_end(self):
        from trust import BOTS

        # Exact guard excerpts from the #6061 and #6041 comments cited in review.
        for n, note in (
            (6061, "the command guard blocks writing its test (#5311)"),
            (6041, "the command guard (#800) refused writing the required test file tools/test_merge.py"),
            (6041, "The command guard (rule #800) refused tools/test_merge.py"),
        ):
            with self.subTest(issue=n):
                cached = issue(n, "Blocked by: #9", last_merge=1798444800, last_release=1798531200)
                live = {n: {**cached, "comments": [
                    {"author": {"login": BOTS[0]}, "body": "Hold released: prior wait ended",
                     "createdAt": "2026-12-29T08:00:00Z"},
                    {"author": {"login": BOTS[0]}, "body": note, "createdAt": "2026-12-29T09:00:00Z"},
                ]}, 9: {"state": "CLOSED"}}
                judged, edits = [], []
                released = AW.release_waits([cached], live.get, lambda *args: edits.append(args) or True,
                                            {9}, now=1800000000, judge=lambda n, _: judged.append(n))
                self.assertEqual(released, [])
                self.assertEqual(edits, [])
                self.assertEqual(judged, [n])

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
                task = issue(6041, "Blocked by: #9", last_merge=1798066800, last_release=1798153200,
                             comments=[
                    {"author": {"login": BOTS[0]}, "createdAt": f"2026-12-2{5 + at}T00:00:00Z", "body": note}
                    for at, note in enumerate(notes)
                ] + [{"author": {"login": BOTS[0]}, "body": "Hold cleared: old wait ended",
                      "createdAt": "2026-12-24T00:00:00Z"}])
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
            {"author": {"login": BOTS[0]}, "body": "The command guard blocks the step until the check passes."}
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
            ("permission", "write access to the project folder is granted"),
            ("money", "the owner approves the renewal charge"),
            ("privacy", "the account ID is removed from the report"),
            ("owner", "the owner chooses the project folder"),
        ):
            with self.subTest(topic=topic):
                task = issue(1, "Blocked by: #8", last_release=1798531200, last_merge=1798444800, comments=[
                    {"author": {"login": BOTS[0]}, "body": f"The {topic} hold remains until {end}.",
                     "createdAt": "2026-12-29T09:00:00Z"},
                    {"author": {"login": BOTS[0]}, "body": "The dependency is being worked on.",
                     "createdAt": "2026-12-29T10:00:00Z"},
                ])
                state, sent, edits = {"comment_review": {}}, [], []
                AW.release_waits([task], {1: task}.get, lambda *args: edits.append(args) or True,
                                 (), 1800000000,
                                 judge=lambda n, _: state["comment_review"].update({str(n): True}))
                self.assertIn(f"Hold: until {end}.", edits[0][3])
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
            {"author": author, "body": "The command guard refused the step.", "createdAt": "2026-12-28T08:00:00Z"},
            {"author": author, "body": "Hold cleared: the guard now accepts the step.",
             "createdAt": "2026-12-29T08:00:00Z"},
        ])
        self.assertEqual(self.release(task), [(1, ["ready-for-agent"], ["blocked"], "")])

    def test_rehold_report_ignores_old_comments_and_prunes_closed_tasks(self):
        from trust import BOTS

        now = 1800000000
        state = {"releases": {"1": {"at": now - 60, "reheld": False},
                              "2": {"at": now - 120, "reheld": False}}}
        task = issue(1, labels=("ready-for-agent",), updatedAt="2027-01-15T08:00:00Z", comments=[
            {"author": {"login": BOTS[0]}, "createdAt": "2026-12-29T08:00:00Z",
             "body": "Hold: until the check passes."},
        ])
        groom.observe_wait_reholds(now, [task], state)
        self.assertEqual(state["releases"], {"1": {"at": now - 60, "reheld": False}})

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
            item = {**issue(1, f"Blocked by: #9\nDue: {date} 10:00"), "last_merge": 1.0}      # #6594: only merged code waits for its date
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
        # #6534 reopened: batches written `Repeated: 4 findings ...` were parked by the value gate, so the message gives the form it reads
        import re
        import value_gate as VG
        form = re.search(r"`(Repeated: <[^>`]+> times)`", msg)
        self.assertIsNotNone(form, msg)
        body = f"Problem: x\nGain: speed\nMeasured: 4 runs\n{form[1].replace('<how often it happened, 3 or more>', '4')}\nTarget: 0\nCheck date: 2027-02-01"
        self.assertEqual(VG.judge("Batch: x", body, ["creator:agent"], "agent", now=now)["verdict"], "accepted")
        self.assertIn("findings that did not happen again stay on their list", msg)      # and the check itself is not talked round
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
    def test_recorded_hold_review_is_not_requested_again(self):
        from unittest.mock import patch
        import watchdog as W

        author = {"login": W.R.trust.OWNER}
        reviewed = "2026-12-30T04:33:00Z"
        task = issue(1, "Blocked by: #9", author=author, updatedAt=reviewed, comments=[
            {"author": author, "createdAt": "2026-12-30T03:00:00Z",
             "body": "The command guard refused the step."},
            {"author": author, "createdAt": reviewed,
             "body": "Hold review: the orchestrator must check the guard refusal."},
        ])
        state, sent = {}, []
        for now in (1800000000, 1800003600):
            with (patch.object(W.time, "time", return_value=now),
                  patch.object(W.R, "gh", side_effect=AssertionError("unexpected GitHub call"))):
                W.auto_wait_pass({"open": [task], "prs": []}, {1: task}.get, self.fail, wait_state=state)
            groom.inbox_waits(now, [task], state, sent.append, lambda _: None)
        self.assertEqual([msg for msg in sent if "#6501" in msg], [])

    def test_review_older_than_updated_at_is_recognised(self):
        import watchdog as W

        author = {"login": W.R.trust.OWNER}
        task = issue(1, "Blocked by: #9", author=author, updatedAt="2026-12-30T05:33:00Z", comments=[
            {"author": author, "createdAt": "2026-12-30T04:33:00Z", "body": "Hold review: the hold stays."},
        ])
        state, sent = {"comment_review": {"1": AW.hold_review(task)}}, []
        groom.inbox_waits(1800000000, [task], state, sent.append, lambda _: None)
        self.assertEqual([msg for msg in sent if "#6501" in msg], [])

    def test_dated_hold_review_form_is_recognised(self):
        import watchdog as W

        author = {"login": W.R.trust.OWNER}
        task = issue(1, "Blocked by: #9", author=author, updatedAt="2026-12-30T02:33:00Z", comments=[
            {"author": author, "createdAt": "2026-12-30T02:33:00Z",
             "body": "Hold review (#6501), 2026-12-30 04:33 Israel time: the hold stays."},
        ])
        self.assertIsNotNone(AW.hold_review(task)["reviewed_at"])

    def test_changed_review_evidence_requests_one_more_review(self):
        from unittest.mock import patch
        import watchdog as W

        author = {"login": W.R.trust.OWNER}
        reviewed = "2026-12-30T04:33:00Z"
        later = "2026-12-30T05:33:00Z"
        for change in ("release", "merge", "trusted comment", "body", "labels", "untrusted comment"):
            with self.subTest(change=change):
                task = issue(1, "Blocked by: #9", author=author, updatedAt=reviewed, comments=[
                    # Without a timestamp this hold still needs a decision after a cutoff.
                    {"author": author, "body": "The command guard refused the step."},
                    {"author": author, "createdAt": reviewed, "body": "Hold review: the hold stays."},
                ])
                state, sent = {}, []
                cache = {"open": [json.loads(json.dumps(task))], "prs": []}

                def run(now):
                    with (patch.object(W.time, "time", return_value=now),
                          patch.object(W.R, "gh", side_effect=AssertionError("unexpected GitHub call"))):
                        W.auto_wait_pass(cache, {1: task}.get, self.fail, wait_state=state)
                    groom.inbox_waits(now, [task], state, sent.append, lambda _: None)
                    return len([msg for msg in sent if "#6501" in msg])

                self.assertEqual(run(1800000000), 0)
                if change == "release":
                    state["releases"] = {"1": {"at": BH.event_time(later)}}
                elif change == "merge":
                    cache["prs"].append({"state": "MERGED", "headRefName": "lane/1", "mergedAt": later})
                elif change == "body":
                    task["body"] += "\nMore context."
                    task["updatedAt"] = later
                elif change == "labels":
                    task["labels"].append("P2")
                    task["updatedAt"] = later
                else:
                    commenter = author if change == "trusted comment" else {"login": "outside-user"}
                    task["comments"].append({"author": commenter, "createdAt": later, "body": "New details."})
                    task["updatedAt"] = later

                expected = 0 if change == "untrusted comment" else 1
                self.assertEqual(run(1800000001), expected)
                self.assertEqual(run(1800003601), expected)

    def test_release_history_still_suppresses_comments_after_daily_report_expires(self):
        from unittest.mock import patch
        import watchdog as W

        author = {"login": W.R.trust.OWNER}
        task = issue(5376, labels=("ready-for-agent",), author=author, comments=[
            {"author": author, "createdAt": "2026-12-23T08:00:00Z",
             "body": "Waits for: the command guard fix"},
        ])
        state = {"releases": {"5376": {"at": 1798531200, "reheld": False}}}
        now = 1800000000
        groom.observe_wait_reholds(now, [task], state)
        sent, lines = [], []
        with (patch.object(W.time, "time", return_value=now),
              patch.object(W.R, "gh", side_effect=AssertionError("unexpected edit"))):
            W.auto_wait_pass({"open": [task], "prs": []}, {5376: task}.get, lines.append, wait_state=state)
        groom.inbox_waits(now, [task], state, sent.append, lines.append)
        self.assertIn("released 0 in 24h", lines[-1])
        self.assertFalse(sent)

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
            if args[:2] == ("issue", "view") and args[3:] == ("--json", "labels"):      # #6798: the live read before the notice
                return 0, json.dumps({"labels": [{"name": "blocked"}]})
            if args[0] == "api" and "/pulls?head=" in args[1]:
                return 0, "[]"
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
        self.assertIn("Blocked by: #9", bodies["3"])      # #6594: still held, now `stuck` with its one line
        self.assertIn("Stuck: ", bodies["3"])
        self.assertFalse(any(c[:3] == ("issue", "edit", "3") and "ready-for-agent" in c and "--add-label" in c for c in calls))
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


HOUR = 3600
T0 = 1_800_000_000      # groom_fake.NOW


def dated(day):
    return f"Due: 2027-02-{day:02} 10:00"


class DateMoves(unittest.TestCase):
    """#6593 point 1: one new date; the second time a decision is asked."""

    def pass_(self, state, body, at, sent, **fields):
        groom.inbox_waits(at, [issue(1, body, **fields)], state, sent.append, lambda line: None)

    def asks(self, sent):
        return [t for t in sent if t.startswith("INBOX DECIDE (#6593)")]

    def test_one_new_date_is_fine_and_the_second_asks(self):
        state, sent = {}, []
        for k, day in enumerate((1, 2)):
            self.pass_(state, dated(day), T0 + k * HOUR, sent)
        self.assertEqual(self.asks(sent), [])
        self.pass_(state, dated(3), T0 + 2 * HOUR, sent)
        self.assertIn("#1", self.asks(sent)[0])
        for word in ("release", "split", "close", "Next step: <who>: <what>", "new date alone is not accepted"):
            self.assertIn(word, self.asks(sent)[0])
        self.pass_(state, dated(4), T0 + 3 * HOUR, sent)      # a plain new date is no answer, and it is asked once
        self.assertEqual(len(self.asks(sent)), 1)
        self.assertTrue(state["holds"]["1"]["asked"])

    def test_a_named_step_answers_and_a_later_move_asks_again(self):
        state, sent = {}, []
        for k, day in enumerate((1, 2, 3)):
            self.pass_(state, dated(day), T0 + k * HOUR, sent)
        step = "\nNext step: orchestrator: start fix round 2"
        self.pass_(state, dated(3) + step, T0 + 3 * HOUR, sent)
        self.assertNotIn("asked", state["holds"]["1"])
        self.pass_(state, dated(5) + step, T0 + 4 * HOUR, sent)
        self.assertEqual(len(self.asks(sent)), 2)

    def test_a_step_without_its_owner_does_not_answer(self):
        state, sent = {}, []
        for k, day in enumerate((1, 2, 3)):
            self.pass_(state, dated(day) + "\nNext step: look again", T0 + k * HOUR, sent)
        self.assertEqual(len(self.asks(sent)), 1)

    def test_a_reading_inside_its_fixed_window_does_not_count(self):
        state, sent = {}, []
        window = "\nWaits for: live reading\nWindow ends: 2027-02-20 10:00"
        for k, day in enumerate((1, 2, 3, 4)):
            self.pass_(state, dated(day) + window, T0 + k * HOUR, sent)
        self.assertEqual((self.asks(sent), state["holds"]["1"]["moves"]), ([], 0))
        later = "\nWaits for: live reading\nWindow ends: 2027-03-20 10:00"      # the window is fixed: moving it does not extend it
        after = due_of("Due: 2027-02-21 10:00")[1]
        for k, day in enumerate((22, 23)):
            self.pass_(state, dated(day) + later, after + k * HOUR, sent)
        self.assertEqual(len(self.asks(sent)), 1)

    def test_a_window_line_on_a_task_that_is_no_reading_counts_as_usual(self):
        state, sent = {}, []
        for k, day in enumerate((1, 2, 3)):
            self.pass_(state, dated(day) + "\nWindow ends: 2027-02-20 10:00", T0 + k * HOUR, sent)
        self.assertEqual(len(self.asks(sent)), 1)

    def test_a_short_release_keeps_the_count_and_a_closed_task_drops_it(self):
        state, sent = {}, []
        for k, day in enumerate((1, 2)):
            self.pass_(state, dated(day), T0 + k * HOUR, sent)
        groom.inbox_waits(T0 + 2 * HOUR, [issue(1, labels=("ready-for-agent",))], state, sent.append, lambda line: None)
        self.pass_(state, dated(3), T0 + 3 * HOUR, sent)
        self.assertEqual(state["holds"]["1"]["moves"], 2)
        groom.inbox_waits(T0 + 4 * HOUR, [], state, sent.append, lambda line: None)
        self.assertEqual(state["holds"], {})

    def test_moves_the_board_already_counted_are_kept(self):
        state, sent = {}, []
        groom.inbox_waits(T0, [issue(1, dated(1))], state, sent.append, lambda line: None, moved_before={"1": 3})
        self.assertEqual(len(self.asks(sent)), 1)

    def test_the_board_count_is_carried_only_at_rollout(self):
        state, sent = {}, []
        groom.inbox_waits(T0, [], state, sent.append, lambda line: None, moved_before={"1": 3})
        groom.inbox_waits(T0 + HOUR, [issue(1, dated(1))], state, sent.append, lambda line: None, moved_before={"1": 3})
        self.assertEqual((self.asks(sent), state["holds"]["1"]["moves"]), ([], 0))

    def test_a_reading_with_a_window_takes_no_board_count(self):
        state, sent = {}, []
        body = dated(1) + "\nWaits for: live reading\nWindow ends: 2027-02-20 10:00"
        after = due_of("Due: 2027-02-21 10:00")[1]
        for at in (T0, after):
            groom.inbox_waits(at, [issue(1, body)], state, sent.append, lambda line: None, moved_before={"1": 3})
        self.assertEqual((self.asks(sent), state["holds"]["1"]["moves"]), ([], 0))

    def test_the_last_next_step_line_is_read(self):
        state, sent = {}, []
        old = "\nNext step: inbox: look at it"
        for k, day in enumerate((1, 2, 3)):
            self.pass_(state, dated(day) + (old if day < 3 else ""), T0 + k * HOUR, sent)
        self.assertTrue(state["holds"]["1"]["undecided"])
        self.pass_(state, dated(3) + old + "\nNext step: orchestrator: start fix round 2", T0 + 3 * HOUR, sent)
        self.assertFalse(state["holds"]["1"]["undecided"])

    def test_no_decision_in_24_hours_starts_the_check_once_an_hour(self):
        state, started = {}, []
        for k, day in enumerate((1, 2, 3)):
            groom.inbox_waits(T0 + k, [issue(1, dated(day))], state, lambda t: None, lambda line: None, decide=started.append)
        for at in (T0 + 23 * HOUR, T0 + 25 * HOUR, T0 + 25 * HOUR + 60):
            groom.inbox_waits(at, [issue(1, dated(3))], state, lambda t: None, lambda line: None, decide=started.append)
        self.assertEqual(started, [[1]])

    def test_the_daily_line_names_the_oldest_waits_from_the_first_hold(self):
        from trust import OWNER

        first = {"author": {"login": OWNER}, "createdAt": "2027-01-05T08:00:00Z", "body": "Hold: until the reading is in."}
        items = [issue(1, "Hold: a", comments=[first], updatedAt="2027-01-15T07:00:00Z"),
                 issue(2, "Hold: b", updatedAt="2027-01-10T08:00:00Z"),
                 issue(3, "Hold: c", updatedAt="2027-01-12T08:00:00Z"),
                 issue(4, "Hold: d", updatedAt="2027-01-14T08:00:00Z")]
        state, lines = {}, []
        groom.inbox_waits(T0, items, state, lambda t: None, lines.append, moved_before={"2": 4})
        self.assertIn("longest: #1 10d (date moved 0x), #2 5d (date moved 4x), #3 3d (date moved 0x)", lines[-1])
        self.assertNotIn("#4 ", lines[-1])


class GuardChange(unittest.TestCase):
    """#6593 point 3: a changed command guard sends the older refusals to the orchestrator, once."""

    def comment(self, at, body):
        from trust import OWNER

        return {"author": {"login": OWNER}, "createdAt": at, "body": body}

    def test_older_refusals_go_once_and_nothing_is_retried(self):
        items = [issue(1, "Hold: the command guard refused a step here; no run retries it.",
                       comments=[self.comment("2027-01-10T08:00:00Z", "The command guard refused this step.")]),
                 issue(2, "", comments=[self.comment("2027-01-14T20:00:00Z", "The command guard refused this step.")]),
                 issue(3, "Hold: the budget guard holds it"),
                 issue(4, "Hold: until the owner answers")]
        state, sent = {}, []
        changed = BH.event_time("2027-01-12T00:00:00Z")
        kw = dict(tell=sent.append, guard_changed=changed)
        for k in range(3):
            groom.inbox_waits(T0 + k * 600, items, state, lambda t: None, lambda line: None, **kw)
        self.assertEqual(len(sent), 1)
        self.assertIn("#1", sent[0])
        for n in ("#2", "#3", "#4"):
            self.assertNotIn(n, sent[0])
        self.assertIn("Nothing retries", sent[0])
        groom.inbox_waits(T0 + 3600, items, state, lambda t: None, lambda line: None, tell=sent.append,
                          guard_changed=BH.event_time("2027-01-15T00:00:00Z"))
        self.assertIn("#2", sent[-1])

    def test_a_failed_send_is_tried_again(self):
        items = [issue(1, "Hold: the command guard refused a step here")]
        state, sent = {}, []

        def down(text):
            raise OSError("gone")

        with self.assertRaises(OSError):
            groom.inbox_waits(T0, items, state, lambda t: None, lambda line: None, tell=down, guard_changed=T0 + 1)
        groom.inbox_waits(T0 + 60, items, state, lambda t: None, lambda line: None, tell=sent.append, guard_changed=T0 + 1)
        self.assertEqual(len(sent), 1)


class SecondCheck(unittest.TestCase):
    """#6593 point 2: the second Opus check, with undo; holds that only one step ends are listed, never released."""

    def setUp(self):
        import groom_fake as K

        self.K = K
        K.flags(groom="on")
        K.TOLD.clear()
        self.addCleanup(os.environ.pop, "HYGIENE_GROOM", None)

    def run_check(self, items, reply="", mode="on", prs=(), state=None):
        K = self.K
        gh = K.FakeGH(items)
        asked = []

        def model(text):
            asked.append(text)
            return True, reply, 1000

        runs = K.setup(groom, gh, prs=prs, root=tempfile.gettempdir())
        if state is not None: (runs / groom.STATE).write_text(json.dumps(state), encoding="utf-8")
        groom.IO["waits"] = model
        K.flags(groom=mode)
        (runs / "inbox_waits.json").write_text(json.dumps(
            {"holds": {str(i["number"]): {"asked": T0 - 25 * HOUR, "moves": 2, "first": T0 - 90 * HOUR} for i in items}}), encoding="utf-8")
        groom.wait_check(T0, runs)
        return gh, asked, runs

    def task(self, n, body, labels=("blocked", "needs-orchestrator", "pack"), **kw):
        return self.K.issue(n, body="## Acceptance\n- [ ] tidy\n\n" + body, labels=labels, **kw)

    def test_release_and_named_step_are_applied_and_can_be_undone(self):
        import groom_apply as GA

        items = [self.task(1, dated(1)), self.task(2, dated(2))]
        reply = "\n".join([json.dumps({"issue": 1, "action": "RELEASE", "reason": "the wait is gone"}),
                           json.dumps({"issue": 2, "action": "STEP", "who": "orchestrator", "step": "start fix round 2"})])
        gh, asked, runs = self.run_check(items, reply)
        self.assertEqual(len(asked), 1)
        self.assertIn("ready-for-agent", gh.issues[1]["labels"])
        self.assertNotIn("blocked", gh.issues[1]["labels"])
        self.assertNotIn("Due:", gh.issues[1]["body"])
        self.assertIn("Next step: orchestrator: start fix round 2", gh.issues[2]["body"])
        self.assertEqual([ok for _, ok, _ in GA.undo(issue=1, gh=gh, runs=runs)], [True])
        self.assertIn("blocked", gh.issues[1]["labels"])
        self.assertIn("Due:", gh.issues[1]["body"])
        groom.wait_check(T0 + 60, runs)      # decided once
        self.assertEqual(len(asked), 1)

    def test_a_task_the_reply_skips_is_not_asked_again_within_the_day(self):
        gh, asked, runs = self.run_check([self.task(1, dated(1))], "no idea")
        groom.wait_check(T0 + HOUR, runs)
        self.assertEqual((len(asked), gh.writes()), (1, []))

    def test_shadow_mode_changes_nothing(self):
        gh, _, runs = self.run_check([self.task(1, dated(1))], json.dumps({"issue": 1, "action": "RELEASE"}), mode="shadow")
        self.assertEqual(gh.writes(), [])
        self.assertIn("RELEASE", (runs / groom.WOULD).read_text(encoding="utf-8"))

    def test_the_checks_step_replaces_the_old_line(self):
        items = [self.task(1, dated(1) + "\nNext step: inbox: look at it")]
        gh, _, _ = self.run_check(items, json.dumps({"issue": 1, "action": "STEP", "who": "orchestrator", "step": "start fix round 2"}))
        body = gh.issues[1]["body"]
        self.assertEqual(len(AW.NEXT_STEP.findall(body)), 1)
        self.assertIn("Next step: orchestrator: start fix round 2", body)

    def test_a_manual_task_and_an_unclassified_hold_comment_stay_held(self):
        from trust import OWNER

        def note(body):
            return {"author": {"login": OWNER}, "createdAt": "2027-01-10T08:00:00Z", "body": body}

        for kind, item in (
            ("owner", self.task(1, dated(1), labels=("blocked", "manual"))),
            ("hold", self.task(1, dated(1), comments=[note("Hold: waits for an access token")])),
            ("hold", self.task(1, dated(1), comments=[note("Waits for: a credit card")])),
        ):
            with self.subTest(kind):
                self.K.TOLD.clear()
                gh, asked, _ = self.run_check([item], json.dumps({"issue": 1, "action": "RELEASE"}))
                self.assertEqual((gh.writes(), asked), ([], []))
                self.assertIn(AW.STEPS[kind], " ".join(self.K.TOLD))

    def test_each_kind_of_hold_is_never_released_and_is_listed_with_one_step(self):
        cases = {
            "guard": "Hold: the command guard refused a step here",
            "permission": "Hold: waits for a permission change",
            "money": "Hold: waits for money for the paid plan",
            "privacy": "Hold: a privacy point is open",
            "secrets": "Hold: waits for the API key secret",
            "owner": "Hold: until the owner answers the card",
        }
        for kind, hold in cases.items():
            with self.subTest(kind):
                self.K.TOLD.clear()
                gh, asked, _ = self.run_check([self.task(1, f"{dated(1)}\n{hold}")],
                                              json.dumps({"issue": 1, "action": "RELEASE"}))
                self.assertEqual((gh.writes(), asked), ([], []))
                told = " ".join(self.K.TOLD)
                self.assertIn("#1", told)
                self.assertIn(AW.STEPS[kind], told)

    def test_an_owner_label_or_a_trusted_hold_comment_holds_too(self):
        from trust import OWNER

        note = {"author": {"login": OWNER}, "createdAt": "2027-01-10T08:00:00Z", "body": "The command guard refused this step."}
        for item in (self.task(1, dated(1), labels=("blocked", "ready-for-human")),
                     self.task(1, dated(1), comments=[note])):
            gh, asked, _ = self.run_check([item], json.dumps({"issue": 1, "action": "RELEASE"}))
            self.assertEqual((gh.writes(), asked), ([], []))

    def test_a_task_still_blocked_by_an_open_task_is_not_released(self):
        gh, _, _ = self.run_check([self.task(1, "Blocked by: #2\n" + dated(1)), self.task(2, "Hold: x", labels=("pack",))],
                                  json.dumps({"issue": 1, "action": "RELEASE"}))
        self.assertIn("blocked", gh.issues[1]["labels"])

    def test_a_close_needs_proof_and_the_reviewer(self):
        line = lambda **kw: self.K.line(issue=1, action="CLOSE", rule=1, **kw)
        gh, _, _ = self.run_check([self.task(1, dated(1))], line(evidence=[]))
        self.assertEqual(gh.issues[1]["state"], "OPEN")
        proven = line(evidence=[{"type": "pr", "ref": 5}])
        kw = dict(prs=[self.K.merged_pr(5, 1)], state={"checked_closes": groom.CHECKED_MIN})
        gh, _, _ = self.run_check([self.task(1, dated(1))], proven, **kw)
        self.assertEqual(gh.issues[1]["state"], "CLOSED")
        import groom_apply as GA
        gh, _, runs = self.run_check([self.task(1, dated(1))], proven, prs=kw["prs"], state={"checked_closes": 0})
        self.assertEqual(gh.issues[1]["state"], "OPEN")      # the close gate of the groomer holds here too


if __name__ == "__main__":
    unittest.main()
