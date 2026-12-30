"""#5830: a ready task that cannot start reads as blocked and names what it waits for; the mark goes when the wait ends."""
import os, sys, tempfile, unittest
from pathlib import Path
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp()
os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import runner  # first: runner_samefile reads it
import auto_wait as AW, blocker_hygiene as BH, doublework, ticket_groom

def issue(n, labels, body="", title="t"):
    return {"number": n, "labels": list(labels), "body": body, "title": title, "comments": []}

RUN = issue(1, ["in-progress"], "Files: tools/a.py")
READY = issue(2, ["ready-for-agent", "pack"], "Files: tools/a.py")

class Repo:
    """A fake GitHub: live read + edit, as the watchdog wires them."""
    def __init__(self, *issues): self.by = {i["number"]: {**i, "labels": list(i["labels"]), "state": "OPEN"} for i in issues}; self.edits = 0
    def read(self, n): return dict(self.by[n]) if n in self.by else None
    def edit(self, n, add, remove, body):
        i = self.by[n]; self.edits += 1
        i["labels"] = [l for l in i["labels"] if l not in remove] + [l for l in add if l not in i["labels"]]
        if body is not None: i["body"] = body
        return True
    def close(self, n): del self.by[n]
    def tick(self, **kw): return AW.tick([dict(i) for i in self.by.values()], self.read, self.edit, **kw)

class SetAndRemove(unittest.TestCase):
    def test_set_names_the_holder_and_remove_when_the_file_is_free(self):
        g = Repo(RUN, READY)
        g.tick()
        i = g.by[2]
        self.assertEqual(set(i["labels"]), {"pack", "blocked", AW.MARK})
        self.assertIn("Waits for #1: same file tools/a.py (auto)", i["body"])
        n = g.edits; g.tick(); self.assertEqual(g.edits, n, "a still-true mark is not written again")
        g.close(1); g.tick()
        self.assertEqual(set(g.by[2]["labels"]), {"pack", "ready-for-agent"})
        self.assertEqual(g.by[2]["body"], READY["body"])

    def test_guard_problem_text_does_not_keep_a_file_wait(self):
        task = {**READY, "body": READY["body"] + "\nProblem: The start guard reads a stale file."}
        repo = Repo(RUN, task)
        repo.tick()
        self.assertIn(AW.MARK, repo.by[2]["labels"])
        repo.close(1)
        repo.tick()
        self.assertEqual(set(repo.by[2]["labels"]), {"pack", "ready-for-agent"})

    def test_a_free_task_is_not_marked(self):
        g = Repo(RUN, issue(2, ["ready-for-agent"], "Files: tools/b.py")); g.tick()
        self.assertEqual(g.edits, 0)

    def test_own_open_pr_or_resume_never_waits(self):
        g = Repo(RUN, READY); g.tick(with_pr={2}); g.tick(resumes=lambda n: n == 2)
        self.assertEqual(g.edits, 0)

    def test_unknown_prs_set_no_new_mark(self):
        g = Repo(RUN, READY); g.tick(with_pr=None)
        self.assertEqual(g.edits, 0)

    def test_blocked_by_an_open_task_reads_blocked_and_is_released(self):
        g = Repo(issue(3, ["pack"], ""), issue(2, ["ready-for-agent"], "Blocked by: #3"))
        g.tick(pending={3})
        self.assertIn("blocked", g.by[2]["labels"]); self.assertIn("Waits for #3 (auto)", g.by[2]["body"])
        g.close(3); g.tick(pending=set())
        self.assertEqual(g.by[2]["labels"], ["ready-for-agent"])

    def test_release_never_frees_a_task_held_for_another_reason(self):
        g = Repo(RUN, READY); g.tick()
        g.by[2]["labels"].append("needs-orchestrator"); g.close(1); g.tick()
        self.assertEqual(set(g.by[2]["labels"]), {"pack", "blocked", "needs-orchestrator"})
        self.assertIn("Waits for: the orchestrator's decision (auto)", g.by[2]["body"])
        self.assertNotIn("same file", g.by[2]["body"])

    def test_a_task_that_started_loses_the_mark(self):
        g = Repo(RUN, READY); g.tick()
        g.by[2]["labels"].append("in-progress"); g.tick()
        self.assertEqual(set(g.by[2]["labels"]), {"pack", "in-progress"})

class EveryBlockedNamesItsWait(unittest.TestCase):
    def test_owner_and_orchestrator_holds_get_a_line(self):
        g = Repo(issue(2, ["blocked", "ready-for-human"], "x"), issue(3, ["blocked", "needs-orchestrator"], "y"))
        g.tick()
        self.assertIn("Waits for: an owner step (auto)", g.by[2]["body"])
        self.assertIn("Waits for: the orchestrator's decision (auto)", g.by[3]["body"])
        g.by[2]["labels"] = ["ready-for-agent"]; g.tick()
        self.assertEqual(g.by[2]["body"], "x")

    def test_a_written_reason_or_a_bare_label_is_left_alone(self):
        g = Repo(issue(2, ["blocked", "needs-orchestrator"], "Hold: the camp"), issue(3, ["blocked"], "y")); g.tick()
        self.assertEqual(g.edits, 0, "a bare label stays bare: the daily groom takes it off")

    def test_a_long_talk_gets_its_line_too(self):
        """The cache keeps the last 20 comments only: the label alone says whose step it is."""
        g = Repo({**issue(3, ["blocked", "needs-orchestrator"], "y"), "comments_cut": True}); g.tick()
        self.assertIn("Waits for: the orchestrator's decision (auto)", g.by[3]["body"])

class OtherPassesLeaveTheMarkAlone(unittest.TestCase):
    MARKED = issue(2, ["blocked", AW.MARK], "Files: tools/a.py\n\nWaits for #1: same file tools/a.py (auto)")

    def test_groomer_does_not_unblock_it(self):
        fixes = ticket_groom.analyze([{**self.MARKED, "state": "OPEN", "updatedAt": ""}], [], 0)["fixes"]
        self.assertNotIn("blocked-no-line", str(fixes))

    def test_no_held_root_and_no_blocked_share(self):
        r = BH.review([dict(self.MARKED), issue(3, ["blocked"], "Blocked by: #2")])
        self.assertEqual(r["roots"], [])
        self.assertEqual(r["blocked"], [3])

    def test_a_marked_owner_order_keeps_its_files(self):
        order = {**self.MARKED, "labels": ["owner-order", "blocked", AW.MARK]}
        self.assertEqual([n for n, _ in doublework.ready_orders([order])], [2])
        by_blocker = {**order, "body": "Files: tools/a.py\n\nWaits for #1 (auto)"}
        self.assertEqual(doublework.ready_orders([by_blocker]), [])

class WatchdogWiring(unittest.TestCase):
    """The real path: watchdog.auto_wait_pass with the cache's label shape and gh's argument shape."""
    def test_marks_and_releases_through_gh(self):
        import json, watchdog
        from unittest import mock
        by = {1: {"number": 1, "state": "OPEN", "labels": [{"name": "in-progress"}], "body": "Files: tools/a.py"},
              2: {"number": 2, "state": "OPEN", "labels": [{"name": "ready-for-agent"}], "body": "Files: tools/a.py\nProblem: The start guard reads a stale file.", "comments": []}}
        def gh(*a):
            if a[:2] == ("label", "create"): return 0, ""
            self.assertEqual(a[:2], ("issue", "edit"))      # the live read is passed in
            i, rest = by[int(a[2])], list(a[3:])
            for flag, val in zip(rest[::2], rest[1::2]):
                if flag == "--add-label": i["labels"].append({"name": val})
                elif flag == "--remove-label": i["labels"] = [l for l in i["labels"] if l["name"] != val]
                elif flag == "--body-file": i["body"] = Path(val).read_text(encoding="utf-8")
                else: self.fail(f"unknown flag {flag}")
            return 0, ""
        R = watchdog.R
        def once():
            cache = {"open": json.loads(json.dumps(list(by.values()))), "prs": []}
            with mock.patch.object(R, "gh", gh), mock.patch.object(R, "files_going", lambda iss: [(i["number"], i["body"]) for i in iss if "in-progress" in i["labels"]]):
                watchdog.auto_wait_pass(cache, lambda n: by.get(n), lambda t: None)
        once()
        self.assertEqual({l["name"] for l in by[2]["labels"]}, {"blocked", "auto-wait"})
        self.assertIn("Waits for #1: same file tools/a.py (auto)", by[2]["body"])
        del by[1]
        with mock.patch.object(R, "guard_refused", return_value=True):
            once()
        self.assertIn(AW.MARK, {l["name"] for l in by[2]["labels"]})
        once()
        self.assertEqual({l["name"] for l in by[2]["labels"]}, {"ready-for-agent"})

class Picker:
    """The runner as holds() and ready_hold.split see it."""
    def __init__(self, used=0, waits=()):
        self.RUNS = Path(tempfile.mkdtemp()); self.used, self.waiting, self.capped = used, set(waits), set()
        self.run_cap = self
    def core_limit_now(self): return 1
    def core_held(self): return self.used
    def ready_issues(self, issues): return [i for i in issues if "ready-for-agent" in i["labels"] and not {"in-progress", "blocked"} & set(i["labels"])]
    def lane_of(self, labels): return "core" if "core" in labels else "pack"
    def side_of(self, labels): return "infra"
    def pr_waits(self, n): return n in self.waiting
    def refused(self, n, labels): return "at the cap" if n in self.capped else ""
    def _resume_file(self, n, k): return self.RUNS / f"{n}_{k}"
    EXPRESS, BREAK_GLASS, CANARY_SLOT, FAST_LANES = 1, ["P0"], 1, 1
    def off_lane(self, n): return False
    select = staticmethod(runner.select)      # the real pick

class PickerHolds(unittest.TestCase):
    """The ready count leaves out what the pick holds, and gives ready-for-agent back when the hold ends."""
    def run_holds(self, g, R, prs=(), now=0):
        issues = [dict(i) for i in g.by.values()]
        held = AW.holds(issues, R, list(prs), now=now)
        g.tick(held=held)

    def check(self, labels, line, hold, free, prs=()):
        g = Repo(issue(2, ["ready-for-agent", *labels], "x")); R = Picker(); hold(R)
        self.run_holds(g, R, prs, now=1000)
        want = {AW.MARK, *labels} | ({"waiting-owner"} if line == AW.MERGE else set())      # #6594: `blocked` only names a task
        self.assertEqual(set(g.by[2]["labels"]), want); self.assertIn(line, g.by[2]["body"])
        n = g.edits; self.run_holds(g, R, prs, now=1060); self.assertEqual(g.edits, n, "the mark does not flip")
        free(R); self.run_holds(g, R, prs, now=2000)
        self.assertEqual(set(g.by[2]["labels"]), {"ready-for-agent", *labels}); self.assertEqual(g.by[2]["body"], "x")

    def test_core_limit(self):
        self.check(["core"], AW.CORE, lambda R: setattr(R, "used", 1), lambda R: setattr(R, "used", 0))

    def test_free_core_slot_marks_none_the_pick_chooses(self):
        g = Repo(issue(2, ["ready-for-agent", "core"]), issue(3, ["ready-for-agent", "core"])); self.run_holds(g, Picker())
        self.assertEqual(g.edits, 0)

    def test_break_glass_and_canary_start_above_a_full_core_limit(self):
        for labels in (["core", "P0", "express"], ["core", "canary"]):
            g = Repo(issue(2, ["ready-for-agent", *labels]), issue(3, ["ready-for-agent", "core"])); self.run_holds(g, Picker(used=1))
            self.assertEqual(set(g.by[2]["labels"]), {"ready-for-agent", *labels})
            self.assertIn(AW.MARK, g.by[3]["labels"], "a plain core task still waits")

    def test_break_glass_and_canary_wait_while_their_slot_is_taken(self):
        for labels in (["core", "P0", "express"], ["core", "canary"]):
            g = Repo(issue(1, ["in-progress", *labels]), issue(2, ["ready-for-agent", *labels])); R = Picker(used=1)
            self.run_holds(g, R); self.assertIn(AW.MARK, g.by[2]["labels"])
            g.close(1); self.run_holds(g, R)
            self.assertEqual(set(g.by[2]["labels"]), {"ready-for-agent", *labels}, "its slot is free, the core limit is still full")

    def test_run_cap(self):
        self.check([], AW.CAP, lambda R: R.capped.add(2), lambda R: R.capped.clear())

    def test_merge_ok_and_own_pr(self):
        pr = [{"number": 9, "state": "OPEN", "headRefName": "lane/2", "labels": [{"name": "owner-merge"}], "body": ""}]
        self.check([], AW.MERGE, lambda R: R.waiting.add(2), lambda R: R.waiting.clear(), prs=pr)

    def test_an_owner_labelled_pr_the_pick_would_start_stays_ready(self):
        g = Repo(issue(2, ["ready-for-agent"]))
        self.run_holds(g, Picker(), [{"number": 9, "state": "OPEN", "headRefName": "lane/2", "labels": [{"name": "owner-merge"}], "body": ""}])
        self.assertEqual(g.edits, 0)

    def test_a_pr_hold_stays_while_other_work_or_the_start_guard_has_the_task(self):
        """Seen live 25 Dec: a task held for its merge OK read ready each time a run took one of its files, though nothing could start it."""
        pr = [{"number": 9, "state": "OPEN", "headRefName": "lane/2", "labels": [{"name": "owner-merge"}], "body": ""}]
        run, body = issue(1, ["in-progress"], "Files: tools/a.py"), "Files: tools/a.py"
        for name in ("same file", "start guard"):
            with self.subTest(name):
                g = Repo(issue(2, ["ready-for-agent"], body)); R = Picker(waits=[2])
                def one(now):
                    iss = [dict(i) for i in g.by.values()]
                    g.tick(held=AW.holds(iss, R, pr, now=now), with_pr={2})
                one(1000); self.assertIn(AW.MERGE, g.by[2]["body"])
                if name == "same file": g.by[1] = {**run, "state": "OPEN"}
                else: R.guard_refused = lambda n: n == 2
                n = g.edits; one(2000)
                self.assertEqual(set(g.by[2]["labels"]), {AW.MARK, "waiting-owner"}); self.assertEqual(g.edits, n)
                R.waiting.clear(); one(3000)
                self.assertEqual(g.by[2]["labels"], ["ready-for-agent"], "the hold ended: ready again, also while that run goes on")

    def test_the_run_cap_park_owns_its_task(self):
        g = Repo(issue(2, ["blocked", AW.MARK], "x")); g.tick(owned=lambda n: True)
        self.assertEqual(g.by[2]["labels"], ["blocked"])

class SecondHoldAndOtherPasses(unittest.TestCase):
    def test_later_manual_hand_leave_no_bare_blocked(self):
        for extra in ("later", "manual", "hand"):
            g = Repo(RUN, READY); g.tick()
            g.by[2]["labels"].append(extra); g.tick()
            self.assertEqual(set(g.by[2]["labels"]), {"pack", "ready-for-agent", extra})
            self.assertEqual(g.by[2]["body"], READY["body"])

    def test_parked_pass_leaves_the_mark(self):
        import parked
        rows = [{"number": 1, "state": "CLOSED", "labels": []}, {"number": 2, "state": "OPEN", "labels": ["blocked", AW.MARK], "body": "Blocked by: #1"}]
        self.assertEqual(parked.unblockable(rows), [])

    def test_the_callers_order_list_decides(self):
        order = issue(1, ["owner-order", "ready-for-agent", "later"], "Files: tools/a.py")
        g = Repo(order, READY); g.tick(orders=[])
        self.assertEqual(g.edits, 0)

class WatchdogCoreHold(unittest.TestCase):
    """The real runner and ready_hold.split behind watchdog.auto_wait_pass: core limit full, then free."""
    def test_core_full_then_free(self):
        import watchdog
        from unittest import mock
        by = {2: {"number": 2, "state": "OPEN", "labels": ["ready-for-agent", "core"], "body": "## Acceptance\n- [ ] x", "comments": []}}
        def gh(*a):
            if a[0] == "label": return 0, ""
            i = by[int(a[2])]
            for flag, val in zip(a[3::2], a[4::2]):
                if flag == "--add-label": i["labels"].append(val)
                elif flag == "--remove-label": i["labels"].remove(val)
                else: i["body"] = Path(val).read_text(encoding="utf-8")
            return 0, ""
        R = watchdog.R
        for used, want in ((R.core_limit_now(), {"core", "auto-wait"}), (0, {"core", "ready-for-agent"})):
            with mock.patch.object(R, "gh", gh), mock.patch.object(R, "core_held", lambda: used):
                watchdog.auto_wait_pass({"open": [dict(by[2], labels=list(by[2]["labels"]))], "prs": []}, by.get, lambda t: None)
            self.assertEqual(set(by[2]["labels"]), want)

    def test_a_task_with_no_lane_label_under_a_full_core_limit(self):
        """#5720: no lane label = core lane and factory side; the real select() reads the order key own_slot hands it."""
        self.assertEqual(AW.own_slot([issue(2, ["ready-for-agent"], "## Acceptance\n- [ ] x")], [], runner, 1, 1), set())

class AutoResumeLeavesTheMark(unittest.TestCase):
    """auto_wait_pass and auto_resume in turn on a reviewed PR held for a merge OK: the mark stays, no comment, no alarm, no auto-resume used."""
    def test_merge_ok_hold_is_not_resumed(self):
        import json, watchdog
        from unittest import mock
        R, n = watchdog.R, 7
        by = {n: {"number": n, "state": "OPEN", "labels": ["ready-for-agent"], "body": "## Acceptance\n- [ ] x"}}
        def gh(*a):
            if a[0] == "label": return 0, ""
            i = by[int(a[2])]
            for flag, val in zip(a[3::2], a[4::2]):
                if flag == "--add-label": i["labels"].append(val)
                elif flag == "--remove-label": i["labels"].remove(val)
                else: i["body"] = Path(val).read_text(encoding="utf-8")
            return 0, ""
        info = {"pr": 9, "mergeable": "MERGEABLE", "verdict": "VERDICT: PASS", "sha": "a" * 40, "review": "", "test": "", "ci_red": []}
        def set_labels(k, add=(), remove=()): by[k]["labels"] = [l for l in by[k]["labels"] if l not in remove] + list(add)
        said = []
        with tempfile.TemporaryDirectory() as d, mock.patch.object(R, "RUNS", Path(d)), mock.patch.object(R, "gh", gh), mock.patch.object(R, "pr_waits", lambda k: True):
            (Path(d) / str(n)).mkdir()
            (Path(d) / str(n) / "merge_ok_hold").write_text(json.dumps({"pr": 9, "sha": "a" * 40}), encoding="utf-8")
            for _ in range(3):
                watchdog.auto_wait_pass({"open": [dict(by[n], labels=list(by[n]["labels"]))], "prs": []}, by.get, lambda t: None)
                self.assertEqual(set(by[n]["labels"]), {AW.MARK, "waiting-owner"})
                got = R.auto_resume([dict(by[n], labels=list(by[n]["labels"]))], lambda k: info, set_labels, lambda k, t: said.append(t), said.append)
                self.assertEqual((got, said), ([], []))
            self.assertEqual(R._count(n, "resumes"), 0)
        self.assertIn(AW.MERGE, by[n]["body"])

class UnreadableGateChangesNothing(unittest.TestCase):
    """The real runner.pr_waits: an owner gate that cannot be read ends no wait and starts none; a readable open gate ends it."""
    def test_error_keeps_the_mark_open_lifts_it(self):
        import json
        from unittest import mock
        R, n, sha = runner, 7, "a" * 40
        info = {"pr": 9, "mergeable": "MERGEABLE", "verdict": "VERDICT: PASS", "sha": sha, "review": "", "test": "", "ci_red": []}
        pr = [{"number": 9, "state": "OPEN", "headRefName": f"lane/{n}", "labels": [], "body": ""}]
        gate = ["error"]
        with tempfile.TemporaryDirectory() as d, mock.patch.object(R, "RUNS", Path(d)), mock.patch.object(R, "resume_lookup", lambda k: info), \
             mock.patch.object(R, "MERGE_OK", lambda *a: gate[0]), mock.patch.object(R, "MERGE_OK_POST", lambda *a: None), mock.patch.object(R, "_mark_refused", lambda *a: None):
            (Path(d) / str(n)).mkdir(); hold = Path(d) / str(n) / "merge_ok_hold"
            hold.write_text(json.dumps({"pr": 9, "sha": sha}), encoding="utf-8")
            g = Repo(issue(n, ["ready-for-agent"], "x"))
            def one(state, now):
                gate[0] = state
                h = json.loads(hold.read_text(encoding="utf-8")); h.pop("checked", None); hold.write_text(json.dumps(h), encoding="utf-8")
                g.tick(held=AW.holds([dict(i) for i in g.by.values()], R, pr, now=now), with_pr={n})
                return set(g.by[n]["labels"])
            self.assertEqual(one("error", 1000), {"ready-for-agent"}, "an unread gate starts no wait")
            self.assertEqual(one("closed", 2000), {AW.MARK, "waiting-owner"})
            self.assertEqual(one("error", 3000), {AW.MARK, "waiting-owner"}, "an unread gate ends no wait")
            self.assertEqual(one("open", 4000), {"ready-for-agent"})

class CoreLimitStillRises(unittest.TestCase):
    def test_a_marked_core_task_counts_as_waiting_and_raises_the_limit(self):
        import json
        from unittest import mock
        task = {**issue(2, ["blocked", AW.MARK, "core"], "## Acceptance\n- [ ] x\n\n" + AW.CORE), "createdAt": "2026-12-01T00:00:00Z"}
        gv, sent, now = {"lanes": 9, "stop": False}, [], 1_000_000
        with tempfile.TemporaryDirectory() as d, mock.patch.object(runner, "RUNS", Path(d)), mock.patch.object(runner, "CORE_LIMIT_FILE", Path(d) / "core_limit.json"), \
             mock.patch.object(runner, "DRY", False), mock.patch.object(runner, "CORE_NOTICE", sent.append), mock.patch.object(runner, "log_line", lambda t: None):
            runner.CORE_LIMIT_FILE.write_text(json.dumps({"limit": 3, "at": 0, "reason": ""}), encoding="utf-8")
            self.assertEqual(runner.core_waiting([task], gv, 3), [2])
            for t in (now, now + 1860): runner.core_limit_pass([task], gv, now=t, core_held_n=3)
            self.assertEqual(runner.core_limit_now(), 4); self.assertEqual(len(sent), 1)

if __name__ == "__main__": unittest.main()
