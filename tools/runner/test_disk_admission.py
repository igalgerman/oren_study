"""#3038 disk admission: a disk stop holds back LOCAL work only, cloud dispatch goes on; the stop opens an SOS with evidence;
the runner reads the disk state file (not the .runs folder). Real runner.pass_now, nothing replaced.
Run: python3 tools/runner/test_disk_admission.py"""
import os, json, tempfile, time
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
from pathlib import Path
import runner as R, diskwatch as D, sos as S; R.FACTORY_MAX = 100   # #3766: not about the factory cap

ok = lambda n: {"number": n, "labels": ["ready-for-agent"], "title": "t", "body": "do x\n\n## Acceptance\n- done\n",
                "author": {"login": "oren-study-bot", "is_bot": True}, "createdAt": "2026-12-01T00:00:00Z", "updatedAt": "2026-12-01T00:00:00Z"}
gv = {"lanes": 3, "stop": False}
_sv = (R.local_lanes_now, R.lanes_now, R.refusal_state, R.dead_state, R.core_held, R.pcload.busy, R.governor_now)
R.local_lanes_now = lambda busy, local=None: 2            # this PC has local lanes configured
R.lanes_now = lambda *a, **k: 2                           # and the cloud has room
R.refusal_state = lambda: {}; R.dead_state = lambda: {}; R.core_held = lambda: 0; R.pcload.busy = lambda runs, now=None: False
def where(chosen): return sorted({w for _, w in chosen})
try:
    sf = R.RUNS / D.STATE
    # no disk stop: both kinds of lanes are open
    D.tick(free_gb=50, cfg={}, path=sf, notify=lambda t: None)
    assert D.stop_lanes_now(R.RUNS) is False
    base = R.pass_now([ok(1), ok(2), ok(3), ok(4)], gv)
    assert "local" in where(base) and "remote" in where(base), base
    # disk stop written by the real tick into the file the runner reads
    D.tick(free_gb=0.5, cfg={}, path=sf, notify=lambda t: None)
    assert D.stop_lanes_now(R.RUNS) is True, "the runner's folder argument must find disk.json"
    got = R.pass_now([ok(1), ok(2), ok(3), ok(4)], gv)
    assert got and where(got) == ["remote"], got           # cloud still dispatched, nothing local
    # stale file never blocks
    sf.write_text(json.dumps({"stop_lanes": True, "at": time.time() - 4000}))
    assert D.stop_lanes_now(R.RUNS) is False
finally:
    R.local_lanes_now, R.lanes_now, R.refusal_state, R.dead_state, R.core_held, R.pcload.busy, R.governor_now = _sv

# SOS: a disk stop is a blocker at once (no 30 min wait) and the evidence is recorded
runs = Path(tempfile.mkdtemp())
D.tick(free_gb=0.4, cfg={}, path=runs / D.STATE, notify=lambda t: None, log=lambda m: None)
ev = D.stop_evidence(runs)
assert ev and "0.4" in ev and "disk" in ev.lower(), ev
log = (runs / "disk_stops.jsonl").read_text().splitlines()
assert len(log) == 1 and json.loads(log[0])["free_gb"] == 0.4, log
D.tick(free_gb=0.3, cfg={}, path=runs / D.STATE, notify=lambda t: None, log=lambda m: None)
assert len((runs / "disk_stops.jsonl").read_text().splitlines()) == 1        # one record per stop, not per tick
b = S.blocker(1_800_000_000, {}, 2, 3, [], None, 0, disk=ev)                  # even with a lane running
assert b and "disk" in b.lower(), b
assert S.blocker(1_800_000_000, {}, 2, 3, [], None, 0, disk=None) is None
w = S.World(0, 0, runs, lambda pid: False, lambda t: 0, lambda t: None)
assert w.disk and "disk" in w.disk.lower(), w.disk
D.tick(free_gb=30, cfg={}, path=runs / D.STATE, notify=lambda t: None, log=lambda m: None)
assert D.stop_evidence(runs) is None
print("test_disk_admission: ok")
