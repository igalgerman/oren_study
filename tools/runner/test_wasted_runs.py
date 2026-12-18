"""#1756: wasted-run count (dead/blocked, parked, restarts, minutes) from the stats events, shown in the daily usage line; a cloud fix/resolve
session silent for stuck_run_minutes (60) is stopped instead of waiting 3 h. Run: python3 tools/runner/test_wasted_runs.py"""
import os, tempfile; RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = RUNS; os.environ["OREN_TEST"] = "1"
import json, sys
from pathlib import Path
sys.argv.append("--dry-run")
import wasted as W, usage_report as U, runner as R

NOW, M = 1_800_000_000, 60
def ev(ts, event, n): return {"ts": NOW - 3600 * 10 + ts, "issue": n, "event": event}
events = [ev(0, "start", 1), ev(30 * M, "merged", 1),                       # good run: not wasted
          ev(0, "start", 2), ev(50 * M, "blocked", 2),                      # blocked: 50 min wasted
          ev(0, "start", 3), ev(20 * M, "start", 3), ev(40 * M, "parked", 3),   # restart (20) + parked (20)
          ev(100 * M, "start", 4)]                                          # still running: not counted
w = W.compute(events, NOW)
assert (w["blocked"], w["parked"], w["restarts"], w["wasted_min"], w["runs"]) == (1, 1, 1, 90, 4), w
assert W.compute([], NOW) is None
old = [{"ts": NOW - 3 * 86400, "issue": 9, "event": "start"}, {"ts": NOW - 3 * 86400 + 600, "issue": 9, "event": "blocked"}]
assert W.compute(old, NOW)["wasted_min"] == 0, "runs that ended before the window are not counted"
assert "wasted-run minutes 90 (blocked 1, parked 1, restarts 1" in W.text(w) and W.text(None) == "wasted-run minutes unknown"
# the daily line shows it; a missing stats file says unknown (never 0)
Path(RUNS, "stats.jsonl").write_text("\n".join(json.dumps(e) for e in events), encoding="utf-8")
U.tick(lambda t: None, now=NOW, enabled=True)
assert "wasted-run minutes 90 (blocked 1" in (Path(RUNS) / "usage_report.txt").read_text(encoding="utf-8")
Path(RUNS, "stats.jsonl").unlink(); Path(RUNS, "usage_report.json").unlink()
U.tick(lambda t: None, now=NOW, enabled=True)
assert "wasted-run minutes unknown" in (Path(RUNS) / "usage_report.txt").read_text(encoding="utf-8").splitlines()[-1]

# the top cause: a cloud fix / resolve session that is silent is stopped after stuck_run_minutes, not after 3 h
class Clock:
    t = 0.0
    def __call__(self): return self.t
    def sleep(self, s): self.t += s
c = Clock()
quiet = lambda: {"state": "working", "line": ""}
r = R.remote_fix(5, None, "VERDICT: FIX x", lambda *a: {"ok": False}, lambda *a, **k: {"ok": True}, quiet, c.sleep, c, 3 * 3600, 60, life=lambda: "same", dead_s=60 * 60)
assert r.startswith("RESULT: STUCK remote fix silent for 60 min") and c.t <= 3700, (r, c.t)
c = Clock()
r = R.remote_task(5, "t", lambda *a, **k: {"ok": True}, quiet, c.sleep, c, 3 * 3600, 60, life=lambda: "same", dead_s=60 * 60)
assert r.startswith("RESULT: STUCK cloud resolve silent for 60 min") and c.t <= 3700, (r, c.t)
c = Clock(); n = [0]
def life2(): n[0] += 1; return str(n[0] // 30)                       # a sign of life every 30 polls keeps it running until done
st = lambda: {"state": "done", "line": "RESULT: DONE x"} if c.t > 7200 else {"state": "working", "line": ""}
assert R.remote_task(5, "t", lambda *a, **k: {"ok": True}, st, c.sleep, c, 3 * 3600, 60, life=life2, dead_s=60 * 60) == "RESULT: DONE x", "a session that shows life is not stopped"
c = Clock()                                                          # no life/dead_s (old callers): the 3 h limit as before
assert R.remote_task(5, "t", lambda *a, **k: {"ok": True}, quiet, c.sleep, c, 3 * 3600, 60).startswith("RESULT: STUCK cloud resolve silent for 180 min")
R.CFG["stuck_run_minutes"] = 0; assert R.stuck_dead_s() is None; R.CFG["stuck_run_minutes"] = 45; assert R.stuck_dead_s() == 2700; R.CFG.pop("stuck_run_minutes")
assert R.stuck_dead_s() == 3600
import tomllib; assert tomllib.loads((Path(R.__file__).parent / "config.toml").read_text(encoding="utf-8"))["stuck_run_minutes"] == 60
# #1339: ONE warning per run past long_run_warn_min (45); nothing is stopped; 0 = off
c = Clock(); w = []; done = lambda: {"state": "done", "line": "RESULT: DONE x"} if c.t > 3600 else {"state": "working", "line": ""}
assert R.wait_remote(done, c.sleep, c, 3 * 3600, 60, warn=lambda: w.append(c.t), warn_s=45 * 60)["state"] == "done" and len(w) == 1 and 2700 <= w[0] < 2800, w
c = Clock(); w = []; R.wait_remote(done, c.sleep, c, 3 * 3600, 60, warn=lambda: w.append(1), warn_s=None); assert w == [], "off = no warning"
c = Clock(); w = []; R.wait_remote(lambda: {"state": "done", "line": "x"}, c.sleep, c, 3600, 60, warn=lambda: w.append(1), warn_s=2700); assert w == [], "a short run is not warned"
c = Clock(); w = []; R.wait_remote(done, c.sleep, c, 3 * 3600, 60, warn=lambda: 1 / 0, warn_s=2700)   # a failing warning never stops the run
R.CFG["long_run_warn_min"] = 0; assert R.long_run_warn_s() is None; R.CFG["long_run_warn_min"] = 30; assert R.long_run_warn_s() == 1800; R.CFG.pop("long_run_warn_min")
assert R.long_run_warn_s() == 2700
assert tomllib.loads((Path(R.__file__).parent / "config.toml").read_text(encoding="utf-8"))["long_run_warn_min"] == 45
# #2053 the window is real: an upper bound (until) leaves out later runs, and the text names the window it counted
U15 = NOW - 9 * 3600 - 15 * M
wu = W.compute(events, NOW, 24, until=U15)
assert (wu["blocked"], wu["parked"], wu["restarts"], wu["wasted_min"]) == (0, 1, 1, 40), wu
w24 = W.compute(events, NOW)
assert "last 24 h" in W.text(w24) and "last 6 h" in W.text(W.compute(events, NOW, 6)), "the text says the real hours"
assert "ending" in W.text(wu) and "last 24 h" not in W.text(wu), W.text(wu)
import tempfile as _t; _r = _t.mkdtemp(); Path(_r, "stats.jsonl").write_text("\n".join(json.dumps(e) for e in events), encoding="utf-8")
assert W.read(NOW, _r, 24, until=U15)["blocked"] == 0 and W.read(NOW, _r, 24)["blocked"] == 1
print("test_wasted_runs: ok")

# #4639: every wasted run gets exactly one cause (from the events between its start and its end); minutes per cause add up to wasted_min
cev = [ev(0, "start", 10), ev(10 * M, "review_fix", 10), ev(40 * M, "blocked", 10),                 # send-back after review: 40
       ev(0, "start", 11), ev(15 * M, "resolve", 11), ev(45 * M, "parked", 11),                     # merge conflict resolve: 45
       ev(0, "start", 12), ev(5 * M, "wait_save", 12), ev(35 * M, "start", 12),                     # waiting: 35 (restart ends it)
       ev(0, "start", 13), ev(25 * M, "start", 13),                                                 # restart, nothing in between: 25
       ev(0, "start", 14), ev(20 * M, "blocked", 14)]                                               # nothing recognised: unexplained 20
wc = W.compute(cev, NOW)
want = {"send-back after review": 40, "merge conflict resolve": 45, "waiting": 35, "restart, nothing in between": 25, "unexplained": 20}
assert wc["causes"] == want, wc["causes"]
assert sum(wc["causes"].values()) == wc["wasted_min"] == 165, wc
assert wc["top_cause"] == "merge conflict resolve", wc
t = W.text(wc); assert "top cause: merge conflict resolve 27%" in t and "blocked 2, parked 1, restarts 2" in t, t
assert W.compute(cev[:0] + [ev(0, "start", 1), ev(5 * M, "merged", 1)], NOW)["causes"] == {}        # nothing wasted: no cause, no top
assert "top cause" not in W.text(W.compute([ev(0, "start", 1), ev(5 * M, "merged", 1)], NOW))
# the sum check holds when the seconds do not divide into whole minutes
odd = [{"ts": NOW - 3600 + s, "issue": n, "event": e} for n, (a, b, e) in enumerate(((0, 100, "blocked"), (0, 100, "parked"), (0, 100, "blocked")), 1) for s, e in ((a, "start"), (b, e))]
wo = W.compute(odd, NOW); assert sum(wo["causes"].values()) == wo["wasted_min"] == 5, wo
print("OK 4639")
