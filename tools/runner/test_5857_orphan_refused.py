"""#5857 (24 Dec, 22:34): herdr restarted and all lanes pollers died with it. orphan_tick, the step that hands their runs to a new poller, ended at the first GitHub read the
budget guard refused: nothing was picked up and no poller came back until a hand start. A refused read skips that issue only.
Run: python3 tools/runner/test_5857_orphan_refused.py"""
import os, sys, json, tempfile, time
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, watchdog as W, ghcache, lanes, remote

NOW = time.time(); ISSUES = (601, 602, 603, 604)
iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 86400))
issues = [{"number": n, "labels": [{"name": "in-progress"}], "title": "t", "createdAt": iso, "comments": [], "body": ""} for n in ISSUES]
ghcache.load = ghcache.view = lambda *a, **k: {"open": issues, "open_complete": True}
for n in ISSUES: (R.RUNS / str(n)).mkdir(parents=True, exist_ok=True); (R.RUNS / str(n) / "where").write_text("remote")
seen_f = R.RUNS / "orphans_seen.json"
queued, passes, live = [], [], []
lanes.queue = lambda runs, i: queued.append(i["number"])
R.hc_json = lambda *a, **k: {}
R.run = lambda cmd, *a, **k: (passes.append(cmd), (0, ""))[1] if "--bg" in cmd else (1, "refused (test)")
# 601 and 603 cannot be read (budget guard), 602 is in the snapshot with an open PR, 604 has no PR
W._orphan_pr = lambda n, comments=None: {602: {"number": 902}, 604: None}.get(n, W._PR_UNREAD)
R.resume_info = lambda n, pj, issue_comments=None: {"pr": pj["number"], "mergeable": "MERGEABLE", "verdict": "", "sha": "s"}
def refuse(n): live.append(n); raise remote.ReadRefused("GitHub read refused: GitHub budget guard")
R.resume_lookup = refuse
first = {str(n): NOW - 3600 for n in ISSUES[:3]}
seen_f.write_text(json.dumps(first))

W._orphan["last"] = 0; W.orphan_tick([])
assert queued == [602], ("the readable orphan is handed over although an earlier read was refused", queued)
assert len(passes) == 1, ("the pass that starts the poller runs", passes)
assert live == [601], ("after one refusal the other issues are not asked again in this run", live)
assert json.loads(seen_f.read_text()) == {k: v for k, v in first.items() if k != "602"}, "the unread ones keep their first-seen time"

# GitHub answers again: they are picked up at once, without a new grace time
R.resume_lookup = lambda n: {"pr": n + 300, "mergeable": "MERGEABLE", "verdict": "", "sha": "s"}
queued.clear(); W._orphan["last"] = 0; W.orphan_tick([])
assert queued[0] == 601 and 603 in queued, queued

# an abandoned step still ends at once (#3719)
def cancel(n): raise remote.StepCancelled("test")
R.resume_lookup = cancel; W._orphan["last"] = 0
try: W.orphan_tick([]); raise SystemExit("StepCancelled was swallowed")
except remote.StepCancelled: pass
print("ok #5857 a refused read skips one orphan, not all")
