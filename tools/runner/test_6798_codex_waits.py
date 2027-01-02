"""#6798: a task Codex just delivered is not reported as waiting with no end, nor as ready-unpickable while Codex works on it.
The wait pass judges a cached snapshot, so each task it is about to list is read live first. GitHub is a fake that answers only the request shapes it serves."""
import json
import os
import tempfile
import unittest
from unittest.mock import patch

os.environ["OREN_TEST"] = "1"
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="codex-waits-")

import groom
import no_lane as NL
import tree_check as TC
import watchdog as W

NOW = 1_800_000_000
STALE = ["ready-for-agent", "pack", "model:sonnet", NL.HAND]      # the snapshot at delivery
DONE = ["ready-for-agent", "pack", "model:sonnet"]


def task(n, labels=STALE, body=""):
    return {"number": n, "title": f"task {n}", "body": body, "labels": list(labels), "state": "OPEN", "comments": []}


class Hub:
    """R.gh for the two live reads; any write or other call fails the test."""
    def __init__(self, labels, prs=(), fail=()):
        self.labels, self.prs, self.fail, self.calls = labels, list(prs), set(fail), []

    def __call__(self, *args, **kw):
        self.calls.append(args)
        if args[:2] == ("issue", "view") and args[3:] == ("--json", "labels"):
            if "issue" in self.fail:
                return 1, "HTTP 502"
            return 0, json.dumps({"labels": [{"name": x} for x in self.labels]})
        owner = W.R.REPO.split("/")[0]
        if args[0] == "api" and len(args) == 2 and args[1].endswith(f"/pulls?head={owner}:lane/7&state=open"):
            if "pr" in self.fail:
                return 1, "HTTP 502"
            mine = self.prs if args[1].startswith(f"repos/{W.R.REPO}/") else []
            return 0, json.dumps(mine)
        raise AssertionError(f"unexpected GitHub call: {args}")


class InboxWaits(unittest.TestCase):
    def run_pass(self, hub, item=None, state=None, now=NOW, blockers=()):
        sent, state = [], {} if state is None else state
        with patch.object(W.R, "gh", hub):
            groom.inbox_waits(now, [item or task(7), *blockers], state, sent.append, log=lambda t: None, live=W._wait_live)
        return [t for t in sent if "have no end condition" in t], state

    def test_delivered_pr_and_no_wait_label_sends_no_notice(self):
        sent, _ = self.run_pass(Hub(DONE, prs=[{"number": 90, "draft": False}]))
        self.assertEqual(sent, [])

    def test_live_wait_label_without_a_pr_is_reported(self):
        # A PR closed without merging is not in the open list either.
        for labels in (STALE, ["blocked"]):
            with self.subTest(labels=labels):
                sent, state = self.run_pass(Hub(labels))
                self.assertEqual(len(sent), 1)
                self.assertIn("#7", sent[0])
                self.assertEqual(state["notified"], {"7": NOW})

    def test_a_draft_pr_does_not_end_the_wait(self):
        sent, _ = self.run_pass(Hub(STALE, prs=[{"number": 90, "draft": True}]))
        self.assertEqual(len(sent), 1)

    def test_failed_live_read_sends_nothing_and_is_tried_again(self):
        for part in ("issue", "pr"):
            with self.subTest(failed=part):
                sent, state = self.run_pass(Hub(STALE, fail=[part]))
                self.assertEqual(sent, [])
                self.assertEqual(state["notified"], {})
                sent, _ = self.run_pass(Hub(STALE), state=state, now=NOW + 60)
                self.assertEqual(len(sent), 1)

    def test_independent_holds_are_reported_as_before_and_nothing_is_written(self):
        # The fake fails the test on any edit: the pass writes no label and no body.
        for label in ("needs-orchestrator", "ready-for-human", "waiting-owner", "blocked"):
            with self.subTest(hold=label):
                item = task(7, labels=[label], body="Hold: money, permission, privacy, owner and guard")
                item["body"] = ""
                sent, _ = self.run_pass(Hub([label], prs=[{"number": 90, "draft": False}]), item=item)
                self.assertEqual(len(sent), 1)
                self.assertEqual(item["labels"], [label])

    def test_a_blocked_by_task_is_not_read_live(self):
        hub = Hub(STALE)
        sent, _ = self.run_pass(hub, item=task(7, body="Blocked by: #8"), blockers=[task(8, labels=["in-progress"])])
        self.assertEqual((sent, hub.calls), ([], []))

    def test_only_tasks_about_to_be_listed_are_read(self):
        _, state = self.run_pass(Hub(STALE))
        hub = Hub(STALE)
        self.run_pass(hub, state=state, now=NOW + 60)
        self.assertEqual(hub.calls, [])


class Unpickable(unittest.TestCase):
    def faults(self, claim_pid, alive):
        runs = W.Path(tempfile.mkdtemp(prefix="tree-claims-"))
        if claim_pid:
            (runs / "codex").mkdir()
            (runs / "codex" / "hand-7.json").write_text(json.dumps({"pid": claim_pid}), encoding="utf-8")
        cache = {"open": [task(7)], "open_complete": True}
        with patch.object(W.R, "RUNS", runs), patch.object(W.R, "pid_alive", alive), patch.object(W.R, "DRY", True), \
             patch.object(W.R, "gh", side_effect=AssertionError("unexpected GitHub call")):
            W.tree_pass(cache, log=lambda t: None)
        state = json.loads((runs / TC.STATE).read_text(encoding="utf-8"))
        return [e["n"] for e in state["faults"].get("ready-unpickable", [])]

    def test_a_live_claim_is_not_unpickable(self):
        self.assertEqual(self.faults(123, lambda pid: True), [])

    def test_a_dead_or_missing_claim_is_still_reported(self):
        self.assertEqual(self.faults(123, lambda pid: False), [7])
        self.assertEqual(self.faults(None, lambda pid: True), [7])


if __name__ == "__main__":
    unittest.main()
