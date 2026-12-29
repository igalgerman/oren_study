"""#6594 (owner, 29 Dec): `blocked` = waits for another open task, nothing else. Readings are `verifying`, refusals and failed runs `stuck`, the owner's turn `waiting-owner`."""
import json, os, sys, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp()
os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import runner  # first: runner_samefile reads it
import auto_wait as AW, blocker_hygiene as BH, groom, no_lane as NL, wait_labels as WL

NEW = {"verifying", "stuck", "waiting-owner"}
FUTURE, PAST = "2099-01-01 10:00", "2020-01-01 10:00"

def issue(n, labels=(), body="", **kw):
    return {"number": n, "labels": list(labels), "body": body, "title": "t", "state": "OPEN", "comments": [], "author": {"login": "igalgerman"}, **kw}

class Repo:
    def __init__(self, *issues): self.by = {i["number"]: {**i, "labels": list(i["labels"])} for i in issues}; self.edits = 0
    def all(self): return [dict(i, labels=list(i["labels"])) for i in self.by.values()]
    def read(self, n): return dict(self.by[n], labels=list(self.by[n]["labels"])) if n in self.by else None
    def edit(self, n, add, remove, body):
        i = self.by[n]; self.edits += 1
        i["labels"] = [l for l in i["labels"] if l not in remove] + [l for l in add if l not in i["labels"]]
        if body is not None: i["body"] = body
        return True
    def labels(self, n): return set(self.by[n]["labels"])
    def relabel(self, **kw): return WL.tick(self.all(), self.read, self.edit, **kw)

class Blocked(unittest.TestCase):
    def test_stays_while_it_names_an_open_task_and_goes_when_the_last_closes(self):
        g = Repo(issue(1, ["in-progress"]), issue(3), issue(2, ["blocked"], "Blocked by: #1, #3"), issue(4, ["blocked"], "Waits for #1 (auto)"))
        g.relabel()
        self.assertIn("blocked", g.labels(2)); self.assertIn("blocked", g.labels(4))
        del g.by[1]; g.relabel()
        self.assertIn("blocked", g.labels(2), "#3 is still open")
        self.assertNotIn("blocked", g.labels(4))
        del g.by[3]; g.relabel()
        self.assertNotIn("blocked", g.labels(2))

    def test_the_pass_runs_every_minute(self):
        self.assertLessEqual(BH.EVERY_S, 300)

class Verifying(unittest.TestCase):
    def test_merged_code_waiting_for_a_reading_is_verifying_not_blocked_and_blocks_nothing(self):
        reading = issue(5, ["blocked"], f"Waits for: a live reading\nDue: {FUTURE}", reading_only=True, last_merge=1.0)
        dated = issue(6, ["blocked"], f"Due: {FUTURE}", last_merge=1.0)
        g = Repo(reading, dated, issue(7, ["ready-for-agent"], "Blocked by: #5"))
        g.relabel()
        for n in (5, 6): self.assertEqual(g.labels(n), {"verifying"})
        by = {i["number"]: i for i in g.all()}
        self.assertEqual(BH.live_edges(by)[7], [], "#6445: a reading does not block other tasks")
        cache = {"open": g.all(), "prs": [{"number": 90, "state": "MERGED", "mergedAt": "2026-12-01T00:00:00Z", "body": "Fixes #5", "headRefName": "lane/5"}]}
        out, _ = BH.with_readings(cache)
        self.assertTrue(next(i for i in out if i["number"] == 5)["reading_only"], "the label keeps it a reading")

class MergeLeftThePrCache(unittest.TestCase):
    """The cache holds the last 100 PRs: a merged task whose PR left it must not read as never merged."""
    def run_pass(self, body, lookup):
        g = Repo(issue(5, ["blocked"], body))
        cache = {"open": g.all(), "prs": [{"number": 90, "state": "MERGED", "mergedAt": "2026-12-01T00:00:00Z", "headRefName": "lane/90", "body": ""}]}
        found, unknown = WL.recall(cache, Path(tempfile.mkdtemp()), lookup, time.time())
        rows, _ = BH.with_readings(cache, found, unknown)
        AW.release_waits(rows, g.read, g.edit, set(), time.time())
        WL.tick([dict(i, labels=list(g.by[i["number"]]["labels"]), body=g.by[i["number"]]["body"]) for i in rows], g.read, g.edit)
        return g.labels(5)

    def test_looked_up_live_it_verifies(self):
        for body in (f"Due: {FUTURE}", f"Due: {PAST}\nWaits for: a live reading", "Waits for: a live reading"):
            self.assertEqual(self.run_pass(body, lambda n: 1.0), {"verifying"}, body)

    def test_unreadable_keeps_the_hold(self):
        def refused(n): raise OSError("read refused")
        for body in (f"Due: {FUTURE}", f"Due: {PAST}"):
            self.assertEqual(self.run_pass(body, refused), {"blocked"}, body)

    def test_never_merged_is_released(self):
        self.assertEqual(self.run_pass(f"Due: {FUTURE}", lambda n: 0), {"ready-for-agent"})

    def test_the_live_lookup(self):
        def find(n, run, state="open", **kw):
            return ({"number": 9, "mergedAt": "2026-12-01T00:00:00Z"} if state == "merged" else None), "r"
        R = SimpleNamespace(remote=SimpleNamespace(find_pr_repo=find), run=None, reopened_at=lambda *a, **kw: "")
        self.assertEqual(WL.merge_time(R, 5), BH.event_time("2026-12-01T00:00:00Z"))
        R.remote.find_pr_repo = lambda *a, **kw: (None, None)
        self.assertEqual(WL.merge_time(R, 5), 0)

    def test_the_answer_is_kept_and_a_pass_over_the_limit_is_unknown(self):
        cache = {"open": [issue(5, ["blocked"], f"Due: {FUTURE}"), issue(6, ["blocked"], f"Due: {FUTURE}")], "prs": []}
        runs, asked = Path(tempfile.mkdtemp()), []
        ask = lambda n: asked.append(n) or 1.0
        self.assertEqual(WL.recall(cache, runs, ask, 1000, limit=1), ({5: 1.0}, {6}))
        self.assertEqual(WL.recall(cache, runs, ask, 1001, limit=1), ({5: 1.0, 6: 1.0}, set()))
        self.assertEqual(asked, [5, 6])

class StuckAndOwner(unittest.TestCase):
    def check(self, i, label, word):
        g = Repo(i); g.relabel()
        self.assertEqual(g.labels(i["number"]) & (NEW | {"blocked"}), {label})
        lines = [ln for ln in g.by[i["number"]]["body"].splitlines() if WL.STATE_LINE.match(ln)]
        self.assertEqual(len(lines), 1, g.by[i["number"]]["body"])
        self.assertIn(word, lines[0])
        n = g.edits; g.relabel(); self.assertEqual(g.edits, n, "written once")

    def test_guard_refusal(self):
        self.check(issue(1, ["blocked"], "Hold: the command guard refused the step"), "stuck", "orchestrator")

    def test_failed_runs_and_a_due_decision(self):
        self.check(issue(1, ["blocked", "parked-final"]), "stuck", "orchestrator")
        self.check(issue(1, ["blocked", "needs-orchestrator"]), "stuck", "orchestrator")

    def test_owner(self):
        self.check(issue(1, ["blocked", "ready-for-human"]), "waiting-owner", "owner")
        self.check(issue(1, ["blocked"], "Hold: the owner adds the API key"), "waiting-owner", "owner")

    def test_released_task_drops_the_state_and_its_line(self):
        g = Repo(issue(1, ["blocked", "needs-orchestrator"], "Text.")); g.relabel()
        g.edit(1, ["ready-for-agent"], ["needs-orchestrator"], None); g.relabel()
        self.assertEqual(g.labels(1), {"ready-for-agent"})
        self.assertEqual(g.by[1]["body"], "Text.")

    def test_a_running_task_waits_for_nothing(self):
        g = Repo(issue(1, ["stuck", "in-progress"])); g.relabel()
        self.assertEqual(g.labels(1), {"in-progress"})

class Picker(unittest.TestCase):
    def test_same_picks_before_and_after_over_the_whole_open_list(self):
        issues = [issue(1, ["in-progress"]), issue(2, ["ready-for-agent"]), issue(3, ["ready-for-agent", "blocked"]),
                  issue(4, ["blocked"], "Blocked by: #1"), issue(5, ["blocked"], f"Due: {FUTURE}", last_merge=1.0),
                  issue(6, ["blocked", "parked-final"]), issue(7, ["blocked", "ready-for-human"]), issue(8, ["ready-for-agent"], "Blocked by: #6"),
                  issue(9, ["ready-for-agent"], f"Due: {FUTURE}"), issue(10, ["blocked"]), issue(11, [], reading_only=True, last_merge=1.0),
                  issue(12, ["blocked", "hand"]), issue(13, ["ready-for-agent"], reading_only=True, last_merge=1.0)]
        g = Repo(*issues)
        before = {i["number"] for i in runner.ready_issues(g.all())}
        g.relabel(limit=100)
        self.assertEqual({i["number"] for i in runner.ready_issues(g.all())}, before)
        self.assertEqual({2, 9, 13} & before, {2, 9, 13})

    def test_never_starts_the_three_states_even_with_the_ready_label(self):
        issues = [issue(n, ["ready-for-agent", s]) for n, s in enumerate(sorted(NEW), 1)]
        self.assertEqual(runner.ready_issues(issues), [])
        self.assertEqual(BH.review(issues)["ready"], [])

class Due(unittest.TestCase):
    def release(self, i, now=None):
        g = Repo(i)
        AW.release_waits(g.all(), g.read, g.edit, set(), now or time.time())
        return g.labels(i["number"])

    def test_without_merged_code_a_future_date_keeps_nothing_out(self):
        for label in ("blocked", "stuck"):
            self.assertEqual(self.release(issue(1, [label], f"Due: {FUTURE}")), {"ready-for-agent"})

    def test_with_merged_code_the_date_waits_and_other_holds_stay(self):
        self.assertEqual(self.release(issue(1, ["blocked"], f"Due: {FUTURE}", last_merge=1.0)), {"blocked"})
        self.assertIn("blocked", self.release(issue(1, ["blocked"], f"Due: {FUTURE}\nHold: owner approval")))

class AutoWaitNames(unittest.TestCase):
    def test_a_wait_that_names_no_task_is_not_blocked(self):
        g = Repo(issue(2, ["ready-for-agent"]))
        AW.tick(g.all(), g.read, g.edit, held={2: AW.CORE})
        self.assertEqual(g.labels(2), {AW.MARK})
        AW.tick(g.all(), g.read, g.edit, held={})
        self.assertEqual(g.labels(2), {"ready-for-agent"})

    def test_a_merge_ok_wait_is_the_owners(self):
        g = Repo(issue(2, ["ready-for-agent"]))
        AW.tick(g.all(), g.read, g.edit, held={2: AW.MERGE})
        self.assertEqual(g.labels(2), {AW.MARK, "waiting-owner"})
        AW.tick(g.all(), g.read, g.edit, held={})
        self.assertEqual(g.labels(2), {"ready-for-agent"})

class WaitsLine(unittest.TestCase):
    def test_the_numbers_are_apart(self):
        issues = [issue(1, ["ready-for-agent"]), issue(2, ["ready-for-agent"]), issue(3, ["blocked"], "Blocked by: #1"),
                  issue(4, ["verifying"]), issue(5, ["verifying"]), issue(6, ["verifying"]),
                  issue(7, ["stuck"]), issue(8, ["stuck"]), issue(9, ["stuck"]), issue(10, ["stuck"]),
                  issue(11, ["waiting-owner"])]
        state = {}
        groom.inbox_waits(time.time(), issues, state, lambda t: None, log=lambda t: None)
        self.assertIn("ready 2, blocked 1, verifying 3, stuck 4, waiting for the owner 1,", state["report"])

class Script(unittest.TestCase):
    def test_check_changes_nothing_then_run_writes_undo_and_counts(self):
        g = Repo(issue(1, ["blocked", "parked-final"]), issue(2, ["blocked", "ready-for-human"]))
        runs = Path(tempfile.mkdtemp())
        out = []
        WL.once(g.all(), g.read, g.edit, runs, check=True, say=out.append)
        self.assertEqual(g.edits, 0); self.assertFalse((runs / WL.UNDO).exists())
        WL.once(g.all(), g.read, g.edit, runs, say=out.append)
        self.assertIn("before: blocked 2", out[-1]); self.assertIn("after: blocked 0, verifying 0, stuck 1, waiting-owner 1", out[-1])
        WL.undo(g.read, g.edit, runs, say=out.append)
        self.assertEqual(g.labels(1), {"blocked", "parked-final"}); self.assertEqual(g.by[1]["body"], "")

if __name__ == "__main__":
    unittest.main()
