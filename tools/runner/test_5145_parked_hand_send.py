"""#5145: a parked (label `blocked`) task with a fresh hand-send mark holds no lane; unparked, the mark counts again (#4124). Fakes only.
Run: python3 tools/runner/test_5145_parked_hand_send.py"""
import os, sys, tempfile, json
os.environ["RUNNER_RUNS"] = RUNS = tempfile.mkdtemp(prefix="runs-5145-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lane_count as L, runner as R, ghcache

T = 1_800_000_000.0
iss = lambda n, *lb: {"number": n, "labels": list(lb)}
runs = Path(RUNS)
L.note_send(runs, 41, T); L.note_send(runs, 42, T)
parked = [iss(41, "blocked", "needs-orchestrator"), iss(42)]          # 41 parked, 42 only messaged
kw = dict(off_lane=lambda n: False, canary_slot=False)

assert L.counted(parked, runs, T + 60, None, **kw) == [42], "a parked task with a fresh mark is not counted"
assert [n for n, _ in L.busy_kinds([42], parked, runs, T + 60)] == [42]
# the lane line (tick -> working.json) counts the same
(runs / "governor.json").write_text(json.dumps({"lanes": 3}))
logs = []
L.tick(T + 61, parked, runs, logs.append, lambda *a, **k: None)
assert L.read_working(runs, T + 62)["labels"] == [42], L.read_working(runs, T + 62)
# unparked: the mark still works
assert L.counted([iss(41), iss(42)], runs, T + 90, None, **kw) == [41, 42], "unparked: counted again"
# a live cloud fix round (fix lock) is not a hand-send mark: it still counts on a blocked task
(runs / "fixlock").mkdir()
(runs / "fixlock" / "43-abc.json").write_text(json.dumps({"at": T}))
assert L.counted(parked + [iss(43, "blocked")], runs, T + 90, None, **kw) == [42, 43]
(runs / "fixlock" / "43-abc.json").unlink()
# the runner's start gate reads the same: lane_fix_state(issues) leaves the parked mark out
import time as _t
real = _t.time; _t.time = lambda: T + 90
try: fx, _fin = R.lane_fix_state(parked)
finally: _t.time = real
assert set(fx) == {42}, fx
print("ok test_5145_parked_hand_send")
