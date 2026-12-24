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
              2: {"number": 2, "state": "OPEN", "labels": [{"name": "ready-for-agent"}], "body": "Files: tools/a.py"}}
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
        del by[1]; once()
        self.assertEqual({l["name"] for l in by[2]["labels"]}, {"ready-for-agent"})

if __name__ == "__main__": unittest.main()
