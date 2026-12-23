"""#3952: every other path that nagged about a PR held by the owner's 'not now' (or a closed / unreadable owner gate). Run: python3 tools/runner/test_3952_notnow.py"""
import os, sys, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import merge_ok, stats, watchdog as W

H, H2 = "a" * 40, "b" * 40
prs = [{"number": n, "headRefOid": H, "state": "OPEN"} for n in (1, 2, 3)]
merge_ok.note_answer(1, H, "not now")
state = {"2": {"notnow": H}}                                    # carried over a merge of main: no noted answer for this head
assert stats.owner_no_prs(prs, state) == {1, 2}, stats.owner_no_prs(prs, state)
assert stats.owner_no_prs([{**p, "headRefOid": H2} for p in prs], state) == set(), "a new head is asked again"
(W.R.RUNS / "mergegap.json").write_text('{"2": {"notnow": "%s"}}' % H)
assert sorted(W.owner_held(prs)) == [1, 2], "the stall alarm and the stuck ladder see the carried 'not now' too"
print("ok #3952 carried 'not now' is one list")

def row(pr, sha, why): return {"pr": pr, "sha": sha, "reason": why}
rows = [row(1, H, "merge refused: PR #1: the owner gate of #1419 is CLOSED (`owner_q.py gate #1419`: no owner_q answer yet)"),
        row(2, H, "merge refused: cannot read the owner gate of #5135"),
        row(3, H, "merge refused: PR is a draft")]
assert W.gate_held(prs, rows) == {1, 2}, W.gate_held(prs, rows)
assert W.gate_held([{**p, "headRefOid": H2} for p in prs], rows) == set(), "another head: nudged again"
print("ok #225 nudge: a closed or unreadable owner gate is silent")
