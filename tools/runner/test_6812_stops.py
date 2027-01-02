"""#6812: every new stop gets one line (cause, next action, who, until when) at once; a technical failure restarts once; the rest goes to the orchestrator in one list after 15 minutes."""
import contextlib, io, json, os, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp()
os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import runner as R  # first: runner_samefile reads it
import auto_wait as AW, due, stuck_ladder as SL, wait_labels as WL

NOW = time.mktime(time.strptime("2027-01-02 17:00", "%Y-%m-%d %H:%M"))
MIN = 60
BOT = {"login": "igalgerman"}

def issue(n, labels=(), body="text", comments=(), title="t"):
    return {"number": n, "labels": list(labels), "body": body, "title": title, "state": "OPEN", "author": BOT,
            "comments": [{"body": b, "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t)), "author": BOT} for b, t in comments]}

class Factory:
    """A small GitHub with the watchdog's pass over it."""
    def __init__(self, *issues):
        self.by = {i["number"]: i for i in issues}
        self.runs, self.sent, self.restarted, self.writes = tempfile.mkdtemp(), [], [], []
        self.answer, self.cards, self.capped, self.confirmed = True, set(), set(), set()

    def read(self, n): return json.loads(json.dumps(self.by[n])) if n in self.by else None

    def edit(self, n, add, remove, body):
        i = self.by[n]; self.writes.append(n)
        i["labels"] = [l for l in i["labels"] if l not in remove] + [l for l in add if l not in i["labels"]]
        if body is not None: i["body"] = body
        return True

    def restart(self, i):
        self.restarted.append(i["number"])
        if self.answer is True: self.by[i["number"]]["labels"] = ["ready-for-agent"]; WL.stop_over(i["number"], self.runs)
        return self.answer

    def go(self, now=NOW, **kw):
        issues = [self.read(n) for n, i in self.by.items() if i["state"] == "OPEN"]
        WL.stop_pass(issues, self.read, self.edit, self.sent.append, self.restart, self.runs, cards=self.cards,
                     capped=self.capped.__contains__, confirmed=self.confirmed.__contains__, now=now, **kw)

    def stop(self, n, why="", labels=("blocked", "needs-orchestrator"), at=NOW, log=""):
        """Task n stops now; why = the runner's own reason ('' = somebody only set the label)."""
        if why: WL.note_stop(n, why, log, self.runs, now=at)
        self.by[n]["labels"] = list(labels)

    def line(self, n):
        got = [ln for ln in self.by[n]["body"].split("\n") if ln.startswith("Stop: ")]
        assert len(got) < 2, got
        return got[0] if got else ""

def factory(*issues):
    f = Factory(*issues, issue(900, ["ready-for-agent"])); f.go(NOW - 60)      # the first pass only learns what stands
    return f

TECHNICAL = ("remote reviewer silent: no VERDICT, report or STUCK line in 45 min: dead, stalled or limit-hit (https://x)",
             'RESULT: STUCK remote fix start failed: {"error":{"kind":"name_taken","message":"a live terminal is already named \\"remote-6445\\""}}',
             "reviewer gave no VERDICT line", "worker gave no RESULT line", "issue-7: no RESULT: line after 3h",
             "in-progress for over 2h with no runner process; marked blocked.",
             "RESULT: STUCK the review comment was refused (HTTP 502)",
             "head moved again after the re-review (exit 8): x")

class Line(unittest.TestCase):
    def test_every_cause_is_written_with_step_who_and_until(self):
        cases = {TECHNICAL[0]: ("technical failure", "runner"), "CI red: tests (1)": ("tests red", "orchestrator"),
                 "VERDICT: FIX CI check failed: tools": ("tests red", "orchestrator"),
                 "merge step failed: CONFLICT in a.py": ("conflict", "orchestrator"),
                 "VERDICT: FIX 1. the test is missing": ("review points left", "orchestrator"),
                 "RESULT: STUCK the command guard refused the step": ("guard or permission", "orchestrator"),
                 "12 model starts (cap 12); the fix was not started": ("cap", "orchestrator"),
                 "RESULT: STUCK something odd": ("the cause could not be read", "orchestrator")}
        for why, (cause, who) in cases.items():
            f = factory(issue(1, ["in-progress"])); f.stop(1, why); f.go()
            self.assertRegex(f.line(1), rf"^Stop: {cause}.*\. Next: .+\. Who: the {who}\. Until: .+ \(auto\)$", why)

    def test_every_named_technical_failure_is_read(self):
        for why in TECHNICAL: self.assertEqual(WL.stop_kind(why), "technical", why)

    def test_a_workers_own_words_are_no_technical_failure(self):
        self.assertEqual(WL.stop_kind("RESULT: STUCK the old session was silent about the format"), "unknown")
        self.assertEqual(WL.stop_kind("re-review of the moved head abc1234: VERDICT: FIX 1. no test"), "review")

    def test_a_review_that_talks_about_the_guard_is_no_refusal(self):
        self.assertEqual(WL.stop_kind("VERDICT: FIX 1. the guard test misses the settings file"), "review")
        self.assertEqual(WL.stop_kind("reviewer gave no VERDICT line: the guard refused the post"), "guard")

    def test_a_wait_for_a_task_names_it(self):
        f = factory(issue(1, ["ready-for-agent"]), issue(2, ["ready-for-agent"]))
        f.by[1].update(labels=["blocked"], body="text\nBlocked by: #2"); f.go()
        self.assertIn("Stop: waits for task #2. ", f.line(1)); self.assertIn("Until: #2 closes", f.line(1))

    def test_the_owners_turn(self):
        f = factory(issue(1, ["ready-for-agent"])); f.stop(1, labels=["blocked", "ready-for-human"]); f.go()
        self.assertIn("Stop: owner. ", f.line(1)); self.assertIn("Who: the owner", f.line(1))

    def test_a_cap(self):
        f = factory(issue(1, ["ready-for-agent"])); f.capped.add(1); f.stop(1, labels=["blocked", "hand"]); f.go()
        self.assertIn("Stop: cap. ", f.line(1))

    def test_the_comment_is_read_when_the_runner_left_no_record(self):
        f = factory(issue(1, ["in-progress"], comments=[("Runner blocked: CI red: tests", NOW)])); f.stop(1); f.go()
        self.assertIn("Stop: tests red. ", f.line(1))
        f = factory(issue(1, ["in-progress"], comments=[("Runner blocked: CI red: tests", NOW - 3600)])); f.stop(1); f.go()
        self.assertIn("could not be read", f.line(1), "an old stop is not the cause of this one")

    def test_written_once_and_gone_with_the_stop(self):
        f = factory(issue(1, ["in-progress"])); f.stop(1, "CI red: x"); f.go(); f.go(NOW + 60); f.go(NOW + 120)
        self.assertEqual(f.writes, [1])
        f.by[1]["labels"] = ["ready-for-agent"]; f.go(NOW + 180)
        self.assertEqual(f.by[1]["body"], "text")

    def test_what_stood_before_the_first_pass_is_no_new_stop(self):
        f = Factory(issue(1, ["stuck"])); WL.note_stop(1, TECHNICAL[0], "", f.runs, now=NOW); f.go(); f.go(NOW + 3600)
        self.assertEqual((f.writes, f.sent, f.restarted), ([], [], []))

    def test_a_dated_reading_and_a_running_task_are_no_stop(self):
        f = factory(issue(1, ["ready-for-agent"]), issue(2, ["in-progress", "blocked"]))
        f.by[1].update(labels=["needs-orchestrator", "later"], body="Due: 2099-01-03 09:00 (orchestrator: read the numbers)")
        f.go(); self.assertEqual(f.writes, [])

class Restart(unittest.TestCase):
    def test_a_technical_failure_restarts_once_within_five_minutes(self):
        for why in TECHNICAL:
            f = factory(issue(1, ["in-progress"])); f.stop(1, why)
            for m in range(5): f.go(NOW + m * MIN)
            self.assertEqual(f.restarted, [1], why); self.assertEqual(f.sent, [], "no model wakes for it")
            self.assertEqual(f.line(1), "")

    def test_the_second_one_goes_to_the_orchestrator_with_both_logs(self):
        f = factory(issue(1, ["in-progress"])); f.stop(1, TECHNICAL[0], log="first log tail")
        f.go(); f.go(NOW + 60)
        f.stop(1, TECHNICAL[2], at=NOW + 3600, log="second log tail")
        for m in range(60, 100): f.go(NOW + m * MIN)
        self.assertEqual(f.restarted, [1]); self.assertEqual(len(f.sent), 1, f.sent)
        for part in ("#1", "first log tail", "second log tail", "silent", "no VERDICT line"): self.assertIn(part, f.sent[0])
        self.assertTrue(WL.no_restart(1, f.runs), "the runner's own auto-resume leaves it too")

    def test_a_failure_after_another_kind_of_stop_is_a_first_one(self):
        runs = tempfile.mkdtemp()
        for k, why in enumerate((TECHNICAL[0], "CI red: x", TECHNICAL[0])): WL.note_stop(1, why, "", runs, now=NOW + k)
        self.assertFalse(WL.no_restart(1, runs))

    def test_a_refused_restart_goes_on_the_list(self):
        f = factory(issue(1, ["in-progress"])); f.answer = False; f.stop(1, TECHNICAL[0])
        for m in range(20): f.go(NOW + m * MIN)
        self.assertEqual(f.restarted, [1]); self.assertEqual(len(f.sent), 1)

    def test_an_old_failure_is_not_the_cause_of_a_hold_set_by_hand(self):
        f = factory(issue(1, ["in-progress"])); WL.note_stop(1, TECHNICAL[0], "", f.runs, now=NOW - 3600)
        f.stop(1); f.go(); f.go(NOW + 60)
        self.assertEqual(f.restarted, [])

class Task(unittest.TestCase):
    def release(self, f, closed):
        issues = [f.read(n) for n, i in f.by.items() if i["state"] == "OPEN"]
        return AW.release_waits(issues, f.read, f.edit, closed, NOW + 300)

    def test_it_is_released_when_the_task_closes(self):
        for body in ("text\nBlocked by: #2", "text\nWaits for #2",
                     f"text\nBlocked by: #2\nDue: 2027-01-03 17:00 (orchestrator: release it; {due.SET_BY})"):
            f = factory(issue(1, ["ready-for-agent"]), issue(2, ["ready-for-agent"]))
            f.by[1].update(labels=["blocked"], body=body); f.go()
            WL.stuck_pass([f.read(1), f.read(2)], f.read, f.edit, f.sent.append, None, f.runs, now=NOW)
            self.assertEqual(self.release(f, []), [], "still open")
            f.by[2]["state"] = "CLOSED"
            self.assertEqual(self.release(f, [2]), [1], body)
            f.go(NOW + 360)
            self.assertIn("ready-for-agent", f.by[1]["labels"]); self.assertEqual(f.line(1), "")

    def test_a_guard_hold_is_not(self):
        f = factory(issue(1, ["ready-for-agent"]), issue(2, ["ready-for-agent"]))
        f.by[1].update(labels=["blocked"], body="Hold: the command guard refused it\nBlocked by: #2"); f.go()
        f.by[2]["state"] = "CLOSED"
        self.assertEqual(self.release(f, [2]), [])

class List(unittest.TestCase):
    def test_one_list_after_fifteen_minutes(self):
        f = factory(*(issue(n, ["in-progress"]) for n in (1, 2, 3)))
        f.stop(1, "CI red: x"); f.go(); f.stop(2, "merge step failed: conflict", at=NOW + 300); f.stop(3, at=NOW + 300)
        for m in range(1, 15): f.go(NOW + m * MIN)
        self.assertEqual(f.sent, [])
        for m in range(15, 60): f.go(NOW + m * MIN)
        self.assertEqual(len(f.sent), 1, "one list, not one wake per task")
        for n in (1, 2, 3): self.assertIn(f"#{n}", f.sent[0]); self.assertIn("on the orchestrator's list", f.line(n))

    def test_the_line_shows_the_decision(self):
        for change, want in ((dict(body="text\nDue: 2027-01-03 09:00 (executor: run it again)", labels=["later"]), "Who: executor. Until: 2027-01-03 09:00"),
                             (dict(body="text\nBlocked by: #2"), "waits for task #2")):
            f = factory(issue(1, ["in-progress"]), issue(2, ["ready-for-agent"])); f.stop(1, "CI red: x")
            for m in range(17): f.go(NOW + m * MIN)
            f.by[1].update(change); f.go(NOW + 18 * MIN); f.go(NOW + 19 * MIN)
            self.assertIn(want, f.line(1))
            for m in range(20, 60): f.go(NOW + m * MIN)
            self.assertEqual(len(f.sent), 1)

    def test_a_decision_in_time_needs_no_list(self):
        f = factory(issue(1, ["in-progress"])); f.stop(1, "CI red: x"); f.go()
        f.by[1]["body"] += "\nDue: 2027-01-03 09:00 (orchestrator: run it again)"
        for m in range(1, 30): f.go(NOW + m * MIN)
        self.assertEqual(f.sent, []); self.assertIn("Decision: ", f.line(1))

    def test_a_confirmed_park_is_a_decision(self):
        f = factory(issue(1, ["in-progress"])); f.capped.add(1); f.confirmed.add(1); f.stop(1)
        for m in range(30): f.go(NOW + m * MIN)
        self.assertEqual(f.sent, []); self.assertIn("Decision: ", f.line(1))

    def test_a_list_that_was_not_sent_is_sent_again(self):
        f = factory(issue(1, ["in-progress"])); f.stop(1, "CI red: x"); f.go()
        with mock.patch.object(f, "sent") as broken:
            broken.append.side_effect = OSError("down"); f.go(NOW + 15 * MIN)
        f.go(NOW + 16 * MIN)
        self.assertEqual(len(f.sent), 1)

class Safety(unittest.TestCase):
    def quiet(self, f, hours=2):
        for m in range(hours * 60): f.go(NOW + m * MIN)
        self.assertEqual((f.restarted, f.sent), ([], []))

    def test_a_guard_or_permission_refusal_only_gets_its_line(self):
        for why in ("RESULT: STUCK the command guard refused the push", "window issue-1 has waited with no QUESTION (permission menu?)",
                    "reviewer gave no VERDICT line: the post was refused by the guard"):
            f = factory(issue(1, ["in-progress"])); f.stop(1, why); self.quiet(f)
            self.assertIn("guard or permission", f.line(1)); self.assertEqual(f.by[1]["labels"], ["blocked", "needs-orchestrator"])
            self.assertTrue(WL.no_restart(1, f.runs)); self.assertTrue(WL.guard_stop(1, f.runs))

    def test_a_refusal_in_the_task_beats_a_technical_failure(self):
        f = factory(issue(1, ["in-progress"], "Hold: the command guard refused it")); f.stop(1, TECHNICAL[0]); self.quiet(f)
        self.assertIn("guard or permission", f.line(1))

    def test_an_owner_card_gets_no_action(self):
        f = factory(issue(1, ["in-progress"])); f.cards.add(1); f.stop(1, TECHNICAL[0]); self.quiet(f)
        self.assertIn("Stop: owner. ", f.line(1))

    def test_796_and_an_owner_hold_are_untouched(self):
        for n, labels, body in ((796, [], "x"), (1, ["keep-owner"], "x"), (1, [], "Hold: until the owner says go")):
            f = factory(issue(n, ["in-progress"], body)); f.stop(n, TECHNICAL[0], ["blocked", *labels]); self.quiet(f)
            self.assertEqual(f.writes, []); self.assertEqual(f.by[n]["body"], body)

    def test_money_and_privacy_never_restart(self):
        f = factory(issue(1, ["in-progress"])); f.stop(1, TECHNICAL[0], ["blocked", "privacy"])
        for m in range(20): f.go(NOW + m * MIN)
        self.assertEqual(f.restarted, []); self.assertEqual(len(f.sent), 1)

class Runner(unittest.TestCase):
    """The runner's side: the record of a stop, one wake less, and its auto-resume."""
    def setUp(self):
        self.said, self.runs = [], Path(tempfile.mkdtemp())
        for name, value in dict(RUNS=self.runs, set_labels=lambda *a, **k: True, gh=lambda *a, **k: (0, ""), tell_orchestrator=self.said.append).items():
            p = mock.patch.object(R, name, value); p.start(); self.addCleanup(p.stop)

    def switch(self, on):
        p = mock.patch.dict(R.CFG, {"stuck": {"stops": on}}); p.start(); self.addCleanup(p.stop)

    def block(self, why): R.block(1, why, self.runs / "run.log")

    def test_a_stop_is_recorded_and_wakes_nobody(self):
        self.switch(True)
        for why in (TECHNICAL[0], "CI red: x"): self.block(why)
        self.assertEqual(self.said, []); self.assertEqual(WL.last_stop(1, self.runs)["kind"], "tests")
        self.block("RESULT: STUCK the command guard refused it")
        self.assertEqual(len(self.said), 1, "a guard refusal is on no list, so it is still told")

    def test_a_run_with_no_process_is_recorded(self):
        self.switch(True); R.block_stuck(1, 2)
        self.assertEqual(WL.last_stop(1, self.runs)["kind"], "technical")

    def test_the_switch_off_is_as_before(self):
        self.switch(False); self.block("CI red: x")
        self.assertEqual(len(self.said), 1); self.assertIsNone(WL.last_stop(1, self.runs))

    def resume(self):
        info = {"pr": 5, "mergeable": "MERGEABLE", "verdict": "", "sha": "a" * 40}
        with mock.patch.object(R, "open_uncovered_blockers", lambda *a: []):
            return R.auto_resume([{"number": 1, "labels": ["blocked", "needs-orchestrator"], "body": ""}], lambda n: info, R.set_labels, lambda n, b: None, self.said.append)

    def test_auto_resume_leaves_a_guard_refusal_and_a_second_failure(self):
        self.switch(True)
        self.block(TECHNICAL[0]); self.assertEqual(self.resume(), [(1, "review")])
        self.block(TECHNICAL[0]); self.assertEqual(self.resume(), [])
        self.block("RESULT: STUCK the command guard refused it"); self.assertEqual(self.resume(), [])

    def test_red_stale_leaves_a_guard_refusal(self):
        self.switch(True); self.block("RESULT: STUCK the command guard refused it")
        import red_stale
        gh = lambda *a: (0, json.dumps({"number": 1, "title": "t", "labels": [], "createdAt": ""}))
        self.assertFalse(red_stale.real_io(gh, lambda t: None, None).resume(1, "fix", "red", "a" * 40))

class Wiring(unittest.TestCase):
    """The watchdog's own pass, with a fake gh."""
    def setUp(self):
        import watchdog as W
        self.W, self.runs, self.sent = W, Path(tempfile.mkdtemp()), []
        self.task, self.merged = issue(1, ["in-progress"]), 0
        def gh(*a, **k):
            if a[:2] == ("issue", "edit"):
                for flag, val in zip(a[3::2], a[4::2]):
                    if flag == "--add-label": self.task["labels"].append(val)
                    elif flag == "--remove-label": self.task["labels"].remove(val)
                    else: self.task["body"] = Path(val).read_text(encoding="utf-8")
            return 0, ""
        for o, name, value in ((R, "gh", gh), (R, "RUNS", self.runs), (W, "_send_to", lambda who, t: self.sent.append((who, t))), (W.importlib, "reload", lambda m: m),
                               (WL, "merge_time", lambda r, n: self.merged)):
            p = mock.patch.object(o, name, value); p.start(); self.addCleanup(p.stop)

    def go(self, on=True, prs=()):
        with mock.patch.dict(R.CFG, {"stuck": {"stops": on}}):
            self.W.auto_wait_pass({"open": [json.loads(json.dumps(self.task))], "prs": list(prs), "open_complete": True}, lambda n: json.loads(json.dumps(self.task)), lambda t: None)

    def broke(self):
        WL.note_stop(1, TECHNICAL[0], "", self.runs); self.task["labels"] = ["blocked", "needs-orchestrator"]

    def test_a_silent_worker_with_no_pr_starts_again_once(self):
        self.go(); self.broke()
        for _ in range(4): self.go()
        self.assertEqual(self.task["labels"], ["ready-for-agent"]); self.assertNotIn("Stop: ", self.task["body"])
        self.assertEqual(R._count(1, "resumes"), 1, "it uses today's count of automatic resumes")
        self.broke()
        for _ in range(4): self.go()
        self.assertNotIn("ready-for-agent", self.task["labels"]); self.assertEqual([w for w, _ in self.sent], ["orchestrator"])

    def go_cached(self, **old):
        """Four passes whose cached copy differs from the live task in these fields."""
        for _ in range(4):
            c = {**json.loads(json.dumps(self.task)), **old}
            if c.get("comments_refused"): c.pop("comments")
            with mock.patch.dict(R.CFG, {"stuck": {"stops": True}}):
                self.W.auto_wait_pass({"open": [c], "prs": [], "open_complete": True}, lambda n: json.loads(json.dumps(self.task)), lambda t: None)

    def test_a_guard_hold_only_the_live_read_shows(self):
        self.go(); self.broke()
        self.task["comments"] = [{"body": "Hold: the command guard refused the push", "author": BOT,
                                  "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}]
        self.go_cached(comments_refused=True)
        self.assertNotIn("ready-for-agent", self.task["labels"])

    def test_a_task_that_is_live_running_closed_or_the_owners_is_not_restarted(self):
        for live in (dict(labels=["in-progress"]), dict(state="CLOSED"), dict(labels=["blocked", "needs-orchestrator", "ready-for-human"]),
                     dict(labels=["blocked", "needs-orchestrator", "keep-owner"])):
            self.setUp(); self.go(); self.broke()
            for _ in range(3):
                if "Stop: technical" not in self.task["body"]: self.go()
            self.assertIn("Stop: technical", self.task["body"])      # the line is written; the restart is the next pass
            self.assertNotIn("ready-for-agent", self.task["labels"])
            old = json.loads(json.dumps(self.task)); self.task.update(live)
            self.go_cached(labels=old["labels"], state="OPEN")
            self.assertNotIn("ready-for-agent", self.task["labels"], live); self.assertEqual(R._count(1, "resumes"), 0, live)

    def test_merged_code_gets_no_new_worker(self):
        self.go(); self.merged = time.time() - 3600; self.broke()
        for _ in range(4): self.go()
        self.assertNotIn("ready-for-agent", self.task["labels"])

    def test_an_open_pr_restarts_through_the_runners_own_resume(self):
        pr = {"number": 5, "state": "OPEN", "isDraft": False, "headRefName": "lane/1", "headRefOid": "a" * 40, "body": "Fixes #1", "comments": [], "commits": [], "labels": []}
        asked = []
        with mock.patch.object(R, "auto_resume", lambda issues, *a: asked.append(issues[0]["number"]) or [(1, "review")]):
            self.go(prs=[pr]); self.broke()
            for _ in range(4): self.go(prs=[pr])
        self.assertEqual(asked[:1], [1]); self.assertNotIn("ready-for-agent", self.task["labels"], "the resume itself writes the labels")

    def test_todays_caps_hold(self):
        def full(): (self.runs / "1").mkdir(exist_ok=True); (self.runs / "1" / "resumes").write_text(str(R.AUTO_RESUMES))
        for cap in (full, lambda: mock.patch.object(R.starts, "hit", lambda n: True).start(), lambda: mock.patch.object(R, "guard_refused", lambda n: True).start()):
            self.setUp(); self.addCleanup(mock.patch.stopall); self.go(); cap(); self.broke()
            for _ in range(4): self.go()
            self.assertNotIn("ready-for-agent", self.task["labels"])
            mock.patch.stopall()

    def test_the_switch_turns_it_off(self):
        self.go(False); self.broke()
        for _ in range(4): self.go(False)
        self.assertNotIn("Stop: ", self.task["body"]); self.assertNotIn("ready-for-agent", self.task["labels"])

    def test_the_switch_is_one_key_and_on(self):
        self.assertIs(SL.rules_of(R.CFG)["stops"], True); self.assertIs(SL.rules_of({"stuck": {"stops": False}})["stops"], False)

class Numbers(unittest.TestCase):
    def test_per_day_how_many_passed_fifteen_minutes_and_the_longest(self):
        f = factory(*(issue(n, ["in-progress"]) for n in (1, 2, 3)), issue(4, ["ready-for-agent"]))
        f.stop(1, TECHNICAL[0]); f.stop(2, "CI red: x"); f.by[3].update(labels=["blocked"], body="Blocked by: #4")
        for m in range(40): f.go(NOW + m * MIN)
        f.by[2]["labels"] = ["ready-for-agent"]; f.go(NOW + 40 * MIN)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(R, "RUNS", Path(f.runs)): self.assertEqual(WL.main(["--stops"]), 0)
        self.assertEqual(out.getvalue().strip(), "2027-01-02: 3 stops (technical 1, tests 1, task 1); 1 passed 15 minutes with no action; longest 40 min")

if __name__ == "__main__": unittest.main()
