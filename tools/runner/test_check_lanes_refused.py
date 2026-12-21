"""#3949: check_lanes finishes fast and still starts a pass for a ready issue when every GitHub PR read is refused or slow (the pass re-checks itself).
Run: python3 tools/runner/test_check_lanes_refused.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, time
from pathlib import Path
import runner as R, watchdog as W
RUNS = Path(tempfile.mkdtemp(prefix="runs-3949-")); R.RUNS = RUNS
calls, reads = [], []
def iss(n, *labels): return {"number": n, "labels": list(labels), "title": "t", "body": "", "createdAt": "2026-01-01T00:00:00Z", "updatedAt": "2026-01-01T00:00:00Z"}
saved = (R.run, R.hc_json, R.pass_now, W.refresh_governor, W._gh_read, W.log, W.tell, R.pr_waits)
try:
    W._gh_read = lambda *a, **k: (0, json.dumps([{**iss(3, "ready-for-agent", "pack"), "labels": [{"name": "ready-for-agent"}, {"name": "pack"}]}]))
    R.run = lambda cmd, **k: (calls.append(cmd), (0, ""))[1]
    R.hc_json = lambda *a, **k: {"address": "orch1"}
    R.pass_now = lambda issues, refuse=None, **k: [(i, "pack") for i in issues if not refuse(i["number"])]   # the real pass_now asks the same refuse once per issue
    W.refresh_governor = lambda issues: None; W.log = lambda *a, **k: None; W.tell = lambda *a, **k: None
    def refused(n): reads.append(n); raise R.remote.ReadRefused("GitHub read refused: skipped: no time left for GitHub (quick budget spent)")
    R.pr_waits = refused
    t0 = time.time(); W.check_lanes([])
    assert time.time() - t0 < 5, "check_lanes must not wait on refused reads"
    assert reads == [3] and len(calls) == 1, ("a refused PR read must still start the pass", reads, calls)
    # the default (sos_tick etc.) is unchanged: a refused read is no candidate
    f = W.refuse_unreadable(refused); assert f(3) is True
    g = W.refuse_unreadable(refused, unknown_ok=True); assert g(3) is False
finally:
    R.run, R.hc_json, R.pass_now, W.refresh_governor, W._gh_read, W.log, W.tell, R.pr_waits = saved
print("ok")
