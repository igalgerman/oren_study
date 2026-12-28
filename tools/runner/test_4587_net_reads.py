"""#4587 round 8: net_due_tick (65-120 s on the main loop) asked for the open-PR list again for EVERY live run after it could not be read (a failed read is never
kept), and read PRs for runs waiting on a review fix, which net_due never ends (#1259). Now one list attempt per pass, and only for runs waiting on their first worker.
Run: python3 tools/runner/test_4587_net_reads.py"""
import os, sys, json, tempfile, time
os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, watchdog as W

R.repos.GAME = None
W.tell = lambda *a, **k: None
lists, looked = [], []
W._pass_prs = lambda rp: lists.append(rp) or None            # the list cannot be read (stale cache, failed live read)
find = lambda n: looked.append(n) or None                    # the per-run live lookup stays: unknown is never 'no PR'
R.find_pr = find

NOW = time.time()
runs = lambda *ns: [{"name": f"run-{n}", "state": "live", "virtual": True} for n in ns]
events = lambda phase, *ns: [{"issue": n, "event": phase, "ts": 1} for n in ns]

W.net_tick(runs(601, 602, 603), now=NOW, say=lambda *a: None, events=events("start", 601, 602, 603))
assert len(lists) == 1, ("an unreadable list was read again for each run", lists)
assert looked == [601, 602, 603], ("every run is still checked", looked)
print("ok net_tick: one list attempt in the pass, every run still checked")

lists.clear(); looked.clear()
W.net_tick(runs(601, 602), now=NOW, say=lambda *a: None, events=events("review_fix", 601, 602))
assert lists == [] and looked == [], ("a run awaiting a review fix is never ended: no read", lists, looked)
print("ok net_tick: no read for a run awaiting a review fix")
