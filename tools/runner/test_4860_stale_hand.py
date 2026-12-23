"""#4860: a stale hand-started owner worker (manual + in-progress, its owner-task tab gone: the watchdog's OWNER-WORKER-STALE) holds no lane; the ones still counted
are named in the pass's 'starts nothing' reason and in the watchdog lanes line. Run: python3 tools/runner/test_4860_stale_hand.py"""
import os, sys, json, tempfile, time
from pathlib import Path
RUNS = tempfile.mkdtemp(prefix="runs-4860-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lane_count as L, runner as R; R.FACTORY_MAX = 100

def it(n, *labels): return {"number": n, "labels": list(labels), "title": f"t{n}", "createdAt": "2026-12-10T01:00:00Z", "body": "## Acceptance\n- [ ] x\n"}
def owner_state(stale, now=None):      # what the watchdog's owner_task_tick saves (.runs/owner_task.json): the reconcile alarms
    al = [{"issue": n, "kind": "stale", "text": f"owner worker #{n} is still open but its herdr tab owner-task-{n} is gone"} for n in stale]
    (Path(RUNS) / "owner_task.json").write_text(json.dumps({"at": time.time() if now is None else now, "alarms": al}), encoding="utf-8")

# 1) a stale one (tab gone) is not counted; one with a live tab still is (#3655 intent kept)
owner_state([3])
assert L.stale_owner(RUNS, time.time()) == {3}
assert L.hand_started([it(3, "manual", "in-progress"), it(4, "manual", "in-progress")], L.stale_owner(RUNS, time.time())) == [4]
assert L.hand_started([it(3, "manual", "in-progress"), it(4, "manual", "in-progress")]) == [3, 4]          # no stale list: as before
owner_state([3], now=time.time() - 3600)                                                                   # an old watchdog record is no evidence: counted again
assert L.stale_owner(RUNS, time.time()) == set()

# 2) the counted ones are named: the NO-START reason (pass) and the watchdog lanes line
assert L.hand_text([4, 7]) == "2 hand-started workers hold the lanes (#4 #7)", L.hand_text([4, 7])
owner_state([])
GV = {"lanes": 2, "stop": False}
def pick(issues): return [c["number"] for c, _ in R.pass_choice(issues, 0, 2, GV, 0, lambda n: False, off=lambda n: False)]
assert pick([it(4, "manual", "in-progress"), it(7, "manual", "in-progress"), it(9, "ready-for-agent")]) == []
assert R.PICK_WHY and "2 hand-started workers hold the lanes (#4 #7)" in R.PICK_WHY[0], R.PICK_WHY
dd = Path(tempfile.mkdtemp(prefix="runs-4860-tick-")); (dd / "governor.json").write_text(json.dumps({"lanes": 2}))
lg = []; L.tick(time.time(), [it(4, "manual", "in-progress"), it(7, "manual", "in-progress"), it(9, "ready-for-agent")], dd, lg.append, lambda *a: None)
assert "2 hand-started workers hold the lanes (#4 #7)" in lg[0], lg

# 3) replay of 20 Dec: 2 allowed lanes, 13 stale hand-started issues -> the startable issue is picked
stale = list(range(101, 114)); owner_state(stale)
assert pick([it(n, "manual", "in-progress", "owner-worker") for n in stale] + [it(9, "ready-for-agent")]) == [9]
# 4) #4870: one worker -> "holds"; a free slot left and a different real cause (open blocker) -> the reason does not blame the hand-started worker
assert L.hand_text([4]) == "1 hand-started worker holds the lanes (#4)", L.hand_text([4])
owner_state([])
blk = it(9, "ready-for-agent"); blk["body"] += "\nBlocked by: #50\n"
assert pick([it(4, "manual", "in-progress"), blk, it(50, "needs-triage")]) == []
assert not (R.PICK_WHY and "hand-started" in R.PICK_WHY[0]), R.PICK_WHY
print("ok: test_4860_stale_hand")
