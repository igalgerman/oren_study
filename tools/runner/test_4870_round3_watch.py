"""#4870 round 3 (watch side): review gaps of PRs #5010, #4945, #4908. Run: python3 tools/runner/test_4870_round3_watch.py
1. lane_count.fix_waiters: a fix-wait marker is rewritten every poll (60 s), so a marker a few polls old is a dead waiter (killed runner, `finally` never ran):
   it no longer holds back new starts for 2 h 10 min (PR #5010).
2. watchdog.owner_held: the stall alarm's held list from the real merge_ok.noted + owner_q.refusal (a rename there must not leave it empty silently, PR #4945).
3. watchdog.orphan_alarm: the orphan-tab state file read / alarm / write path of owner_task_tick (named once, PR #4908)."""
import os, sys, json, tempfile
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
import lane_count as L

T = 1_800_000_000

# ---- 1. a fix-wait marker is fresh only for a few polls ----
d = Path(tempfile.mkdtemp())
L.mark_fix_wait(d, 9, ["P2"], T)
assert 9 in L.fix_waiters(d, T + 60) and 9 in L.fix_waiters(d, T + 240), "a live waiter (rewritten every 60 s) is seen"
assert 9 not in L.fix_waiters(d, T + 600), "a marker 10 min old is a dead waiter (the runner was killed): no lane kept for it"
print("ok 1 fix-wait marker freshness")

import runner as R, watchdog as W, merge_ok, owner_q as OQ

# ---- 2. the held list from the owner's noted 'not now' ----
_ST = {}
OQ._state = lambda: _ST; OQ._save = lambda st: None
merge_ok.note_answer(701, "h701", "not now")
merge_ok.note_answer(702, "h702", "yes")
prs = [{"number": 701, "state": "OPEN", "headRefOid": "h701"}, {"number": 702, "state": "OPEN", "headRefOid": "h702"},
       {"number": 703, "state": "OPEN", "headRefOid": "h703"}, {"number": 704, "state": "MERGED", "headRefOid": "h704"}, {"bad": 1}]
merge_ok.note_answer(704, "h704", "no")
assert W.owner_held(prs) == [701], W.owner_held(prs)
assert W.owner_held([{"number": 701, "state": "OPEN", "headRefOid": "new-head"}]) == [], "a new head is asked again: not held"
print("ok 2 owner_held")

# ---- 3. orphan owner-task tabs: alarmed once, remembered in the state file ----
runs = Path(tempfile.mkdtemp())
terms = {"owner-task-77": {"status": "idle", "idle_s": 10 ** 6}, "run-5": {"status": "idle", "idle_s": 10 ** 6}}
got = []
W.orphan_alarm([], terms, runs, lambda rule, subj, text: got.append((rule, subj)))
assert got == [("OWNER-WORKER-ORPHAN", "#77")], got
assert json.loads((runs / "owner_task_orphans.json").read_text(encoding="utf-8")) == ["owner-task-77"]
W.orphan_alarm([], terms, runs, lambda rule, subj, text: got.append((rule, subj)))
assert len(got) == 1, "named once"
W.orphan_alarm([], {}, runs, lambda *a: got.append(a))
assert json.loads((runs / "owner_task_orphans.json").read_text(encoding="utf-8")) == [], "a gone tab is forgotten"
print("ok 3 orphan_alarm")
print("ALL OK")
