"""#6722: a waiting task is not shown as stuck, a stuck task has a line with a day, and the orchestrator gets one list when those days pass."""
import os, sys, tempfile, time, unittest
from unittest import mock
from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp()
os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import runner  # first: runner_samefile reads it
import auto_wait as AW, blocker_hygiene as BH, due, hygiene_summary as HS, task_state as TS, wait_labels as WL

def at(s): return time.mktime(time.strptime(s, "%Y-%m-%d %H:%M"))
NOW = at("2026-12-30 21:00")
H = 3600

def issue(n, labels=(), body="", title="t", comments=()):
    return {"number": n, "labels": list(labels), "body": body, "title": title, "state": "OPEN", "comments": list(comments),
            "author": {"login": "igalgerman"}}

def state(i, *others, now=NOW):
    all_ = [i, *others]
    return TS.of(i, TS.facts(all_, now=now))[0]

class Repo:
    def __init__(self, *issues): self.by = {i["number"]: {**i, "labels": list(i["labels"])} for i in issues}
    def all(self): return [dict(i, labels=list(i["labels"])) for i in self.by.values()]
    def read(self, n): return dict(self.by[n], labels=list(self.by[n]["labels"])) if n in self.by else None
    def edit(self, n, add, remove, body):
        i = self.by[n]
        i["labels"] = [l for l in i["labels"] if l not in remove] + [l for l in add if l not in i["labels"]]
        if body is not None: i["body"] = body
        return True
    def labels(self, n): return set(self.by[n]["labels"])
    def body(self, n): return self.by[n]["body"]

# The 14 records of 30 Dec that were not stuck: the shape of each open record, as it read before the hand correction.
DAY_WAITS = {
    6672: "Due: 2027-01-03 09:00 (orchestrator: read one full day after PR 6689 merged; post LIVE and close)",
    6670: "Due: 2027-01-02 09:00 (orchestrator: read the server check for one full day)",
    6659: "Due: 2026-12-31 08:00 (orchestrator: PR 6660 merged; the LIVE point needs 24 h)",
    6592: "Due: 2026-12-31 01:00 (orchestrator: read one day of worker count, reason and meter)",
    6540: "Due: 2026-12-31 13:15 (orchestrator: 48 h after the merge write LIVE: merges per hour and red mains)",
    6537: "Due: 2027-01-01 20:00 (orchestrator: search the watchdog logs for skipped due passes)",
    5998: "Due: 2026-12-31 09:00 (orchestrator: read the D1 meter, at most 16,100 = post LIVE and close)",
    5777: "Due: 2026-12-31 10:00\nNext step: orchestrator: on 31 Dec 10:00 read the request logs, then LIVE line and close",
    5719: "Due: 2027-01-01 04:00 (orchestrator: run script_heads.py count, post LIVE:, close if 0)",
    5699: "Due: 2027-01-01 10:00 (orchestrator: read the ledger, then check the real credit against the monthly settings)",
    5547: "Due: 2026-12-31 14:00 (orchestrator: read the F7 row in the health store; green = post LIVE and close)",
}
NAMED = {5847: "Waits for: live reading, after #6691 closes\nBlocked by: #6691", 6665: "Blocked by: #5918"}

class Records(unittest.TestCase):
    def setUp(self):      # the records are dated: the code under test reads the clock of 30 Dec, not today's
        clock = mock.patch("time.time", return_value=NOW)
        clock.start(); self.addCleanup(clock.stop)

    def test_an_unbuilt_dated_task_still_blocks_its_dependents(self):
        body, dependent = DAY_WAITS[6592], issue(2, ["blocked"], "Blocked by: #1")
        for labels in (["stuck"], ["blocked", "needs-orchestrator"]):
            g = Repo(issue(1, labels, body), dependent)
            WL.tick(g.all(), g.read, g.edit)
            self.assertIn("later", g.labels(1))
            self.assertEqual(BH.live_edges({i["number"]: i for i in g.all()})[2], [1])
            self.assertEqual(state(g.by[2], g.by[1]), "blocked")
        g = Repo(issue(9, ["ready-for-agent"]), dependent); runs = tempfile.mkdtemp()      # the needs-orchestrator branch
        def decided(): WL.stuck_pass(g.all(), g.read, g.edit, lambda t: None, lambda n, t: None, runs, now=NOW)
        decided()
        g.by[1] = issue(1, ["needs-orchestrator"], "text"); decided()
        g.by[1]["body"] += "\nDue: 2027-01-02 09:00 (orchestrator: read it)"; decided()
        self.assertEqual(g.labels(1), {"later"})
        self.assertFalse(BH.never_blocks(g.by[1]))
        g.by[1]["labels"] = ["ready-for-agent"]      # released: the script's line goes
        WL.tick(g.all(), g.read, g.edit)
        self.assertNotIn(WL.BLOCK_LINE, g.body(1))

    def test_a_merged_dated_task_frees_its_dependents(self):
        g = Repo({**issue(1, ["stuck"], DAY_WAITS[6592]), "last_merge": NOW - H})
        WL.tick(g.all(), g.read, g.edit)
        self.assertNotIn(WL.BLOCK_LINE, g.body(1))

    def test_a_dated_record_waits_for_its_day(self):
        for n, body in DAY_WAITS.items():
            for labels in (["stuck"], ["blocked", "needs-orchestrator"]):
                self.assertNotEqual(state(issue(n, labels, body)), "stuck", (n, labels))
                g = Repo(issue(n, labels, body)); WL.tick(g.all(), g.read, g.edit)
                self.assertNotIn("stuck", g.labels(n), n)
                self.assertNotEqual(state(g.by[n]), "stuck", n)

    def test_when_the_day_passes_it_is_stuck_again(self):
        self.assertEqual(state(issue(1, ["later"], DAY_WAITS[6592]), now=at("2026-12-31 02:00")), "stuck")

    def test_a_named_open_task_reads_as_blocked(self):
        for n, body in NAMED.items():
            other = issue(int(body.rsplit("#", 1)[1]), ["ready-for-agent"])
            g = Repo(issue(n, ["stuck", "needs-orchestrator"], body), other)
            WL.stuck_pass(g.all(), g.read, g.edit, lambda t: None, lambda n, t: None, tempfile.mkdtemp(), now=NOW)
            WL.tick(g.all(), g.read, g.edit)
            self.assertEqual(state(g.by[n], other), "blocked", (n, g.by[n]))

    def test_a_rolling_list_is_not_stuck(self):
        self.assertNotEqual(state(issue(5805, ["blocked", "needs-orchestrator", "followup"], "Hold: a list", "Polish backlog (x)")), "stuck")

    def test_a_guard_or_permission_refusal_stays_stuck(self):
        for body in ("Hold: the command guard refused the step\nDue: 2027-01-02 09:00 (orchestrator: check)",
                     "Due: 2027-01-02 09:00 (orchestrator: supervised guard session opens the PR)"):
            self.assertEqual(state(issue(1, ["stuck"], body)), "stuck", body)

class Decided(unittest.TestCase):
    """needs-orchestrator goes once a decision was written after the label."""
    def run_pass(self, g, runs, now=NOW):
        sent = []
        WL.stuck_pass(g.all(), g.read, g.edit, sent.append, lambda n, t: None, runs, now=now)
        return sent

    def test_a_decision_written_after_the_label_ends_it(self):
        for change in (lambda i: i.update(body=i["body"] + "\nDue: 2027-01-02 09:00 (orchestrator: read it)"),
                       lambda i: i.update(body=i["body"] + "\nBlocked by: #2"),
                       lambda i: i.update(labels=["ready-for-agent", "needs-orchestrator"])):
            runs = tempfile.mkdtemp()
            g = Repo(issue(9, ["ready-for-agent"]), issue(2, ["ready-for-agent"]))
            self.run_pass(g, runs)
            g.by[1] = issue(1, ["blocked", "needs-orchestrator"], "text")
            self.run_pass(g, runs)
            self.assertIn("needs-orchestrator", g.labels(1), "no decision yet")
            change(g.by[1]); self.run_pass(g, runs)
            self.assertNotIn("needs-orchestrator", g.labels(1))
            self.assertNotEqual(state(g.by[1], g.by[2]), "stuck")

    def test_an_old_date_is_no_decision(self):
        runs = tempfile.mkdtemp()
        g = Repo(issue(9, ["ready-for-agent"])); self.run_pass(g, runs)
        g.by[1] = issue(1, ["blocked", "needs-orchestrator"], "Due: 2027-01-02 09:00 (orchestrator: read it)")
        self.run_pass(g, runs); self.run_pass(g, runs)
        self.assertIn("needs-orchestrator", g.labels(1), "the date stood before the label")

    def test_a_ready_task_that_gets_the_label_keeps_it(self):
        runs = tempfile.mkdtemp()
        g = Repo(issue(9, ["ready-for-agent"])); self.run_pass(g, runs)
        g.by[1] = issue(1, ["ready-for-agent", "needs-orchestrator"], "read me")
        self.run_pass(g, runs); self.run_pass(g, runs)
        self.assertIn("needs-orchestrator", g.labels(1), "nothing was decided")

    def test_a_task_another_pass_just_changed_keeps_its_clock(self):
        runs = tempfile.mkdtemp()
        g = Repo(issue(1, ["stuck"], "Hold: a")); self.run_pass(g, runs)
        WL.stuck_pass(g.all(), g.read, g.edit, lambda t: None, lambda n, t: None, runs, now=NOW + H, skip={1})
        self.run_pass(g, runs, NOW + 25 * H)
        self.assertEqual(WL.stuck_old(runs, NOW + 25 * H), 1)

    def test_the_first_pass_takes_a_standing_decision(self):
        g = Repo(issue(5998, ["verifying", "needs-orchestrator"], DAY_WAITS[5998]))
        self.run_pass(g, tempfile.mkdtemp())
        self.assertEqual(g.labels(5998), {"verifying"})

    def test_a_closed_task_loses_the_label(self):
        runs = tempfile.mkdtemp()
        g = Repo(issue(1, ["blocked", "needs-orchestrator"], "x")); self.run_pass(g, runs)
        g.by[1]["state"] = "CLOSED"
        WL.stuck_pass([], g.read, g.edit, lambda t: None, lambda n, t: None, runs, now=NOW)
        self.assertNotIn("needs-orchestrator", g.labels(1))

class StuckLine(unittest.TestCase):
    def setUp(self):
        self.runs = tempfile.mkdtemp(); self.sent = []; self.cards = []

    def go(self, g, now=NOW):
        WL.stuck_pass(g.all(), g.read, g.edit, self.sent.append, lambda n, t: self.cards.append(n), self.runs, now=now)

    def test_without_a_line_it_gets_a_day_within_24_hours_once(self):
        g = Repo(issue(1, ["stuck"], "Hold: something broke"), issue(2, ["stuck"], "no line at all\nDue: 2020-01-01 10:00"))
        self.go(g)
        for n in (1, 2):
            d = due.due_of(g.body(n))
            self.assertTrue(NOW < d[1] <= NOW + 24 * H, g.body(n))
            self.assertIn("(orchestrator: ", due.due_line(g.body(n)))
            self.assertEqual(state(g.by[n]), "stuck", "the script's day is a deadline, not a wait")
        first = g.body(1); self.go(g, NOW + H)
        self.assertEqual(g.body(1), first)
        self.assertEqual(self.sent, [])

    def test_older_date_lines_do_not_push_the_new_one_out(self):
        g = Repo(issue(1, ["stuck"], "Due: 2020-01-01 10:00\nDue: 2020-02-01 10:00"))
        self.go(g); first = g.body(1); self.go(g, NOW + 60); self.go(g, NOW + 120)
        self.assertEqual(g.body(1), first)
        self.assertIn("set by script #6722", due.due_line(first))

    def test_a_line_with_who_step_and_day_stays(self):
        body = "Due: 2027-01-02 09:00 (orchestrator: set the supervised guard session)"
        g = Repo(issue(1, ["stuck"], body)); self.go(g)
        self.assertEqual(g.body(1), body)

    def test_one_list_when_the_days_pass(self):
        g = Repo(issue(1, ["stuck"], "Hold: a"), issue(2, ["stuck"], "Hold: b")); self.go(g)
        self.go(g, NOW + 25 * H)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("#1", self.sent[0]); self.assertIn("#2", self.sent[0])
        self.go(g, NOW + 30 * H)
        self.assertEqual(len(self.sent), 1, "once")

    def test_a_failed_send_is_retried(self):
        g = Repo(issue(1, ["stuck"], "Hold: a")); self.go(g)
        def refuse(t): raise OSError("no tab")
        WL.stuck_pass(g.all(), g.read, g.edit, refuse, lambda n, t: None, self.runs, now=NOW + 25 * H)
        self.go(g, NOW + 25 * H + 60)
        self.assertEqual(len(self.sent), 1)

    def test_one_new_date_is_taken_and_a_second_refused(self):
        g = Repo(issue(1, ["stuck"], "Hold: a")); self.go(g); self.go(g, NOW + 25 * H)
        first = "Hold: a\nDue: 2027-01-02 09:00 (orchestrator: set the supervised guard session)"
        g.by[1]["body"] = first; self.go(g, NOW + 26 * H)
        self.assertEqual(g.body(1), first)
        g.by[1]["body"] = "Hold: a\nDue: 2027-01-09 09:00 (orchestrator: later)"; self.go(g, NOW + 27 * H)
        self.assertEqual(g.body(1), first)
        self.go(g, at("2027-01-02 10:00"))
        self.assertIn("refused", self.sent[-1])

    def test_refusals_are_dated_never_released_and_the_owner_gets_a_card(self):
        g = Repo(issue(1, ["stuck"], "Hold: the command guard refused it"),
                 issue(2, ["waiting-owner"], "Hold: needs a permission change"))
        self.go(g); self.go(g, NOW + 30 * H)
        self.assertEqual((g.labels(1), g.labels(2)), ({"stuck"}, {"waiting-owner"}))
        for n in (1, 2): self.assertTrue(due.due_of(g.body(n)), n)
        self.assertEqual(self.cards, [2])

    def test_the_release_pass_leaves_a_script_dated_task(self):
        g = Repo(issue(1, ["stuck"], "Hold: a")); self.go(g)
        g.by[1]["body"] = g.body(1).replace("Hold: a\n", "")
        AW.release_waits(g.all(), g.read, g.edit, set(), NOW)
        self.assertEqual(g.labels(1), {"stuck"})

    def test_the_script_date_is_no_hold_word_no_date_move_and_no_reminder(self):
        g = Repo(issue(1, ["stuck"], "text")); self.go(g)
        self.assertEqual(AW.held_kind(g.by[1]), "")
        holds = {}
        AW.track_holds(NOW, {1: g.by[1]}, {1}, holds, {"1": NOW})
        self.assertNotIn("due", holds["1"])
        self.assertEqual(due.candidates(g.all(), NOW + 48 * H), [])

    def test_the_board_line_counts_the_ones_over_24_hours(self):
        g = Repo(issue(1, ["stuck"], "Hold: a")); self.go(g)
        self.assertEqual(WL.stuck_old(self.runs, NOW + H), 0)
        self.go(g, NOW + 25 * H)
        self.assertEqual(WL.stuck_old(self.runs, NOW + 25 * H), 1)
        self.assertIn("תקועות מעל 24 שעות: 1", HS.board_line({"open": 5, "stuck_old": 1}))
        self.assertIn("תקועות מעל 24 שעות: 0", HS.board_line({"open": 5, "stuck_old": 0}))
        self.assertIn("תקועות מעל 24 שעות: 2", HS.build([], {"open": 5, "stuck_old": 2}, None, NOW)[0])

if __name__ == "__main__":
    unittest.main()
