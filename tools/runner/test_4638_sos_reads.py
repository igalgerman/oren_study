"""#4638: sos_tick read `gh issue list --limit 5000 --json ...comments` LIVE every 2 min (the cache refused it whenever one issue had more than 20 comments: comments_cut),
the slow call that got the step abandoned at 240 s. Now: the issues come from the gh cache (the last 20 comments are what the stall alarm needs); a live read only when
the cache is missing or incomplete. Live reads per loop do not grow with the number of ready issues.
Run: python3 tools/runner/test_4638_sos_reads.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import fakegh; fakegh.install()
import sys
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, watchdog as W

def issue(n, cut=False):
    return {"number": n, "labels": [{"name": "ready-for-agent"}], "createdAt": "2026-12-01T00:00:00Z", "updatedAt": "2026-12-01T00:00:00Z", "title": f"t{n}", "body": "b",
            "author": {"login": "x"}, "comments": [], **({"comments_cut": True} if cut else {})}
def run(count, complete=True, cut=True):
    cache = {"ts": 1.0, "open": [issue(i, cut and i % 2 == 0) for i in range(1, count + 1)], "open_complete": complete, "closed": []}
    live = []
    W.ghcache_load = lambda: cache
    W._gh_read = lambda *a: (live.append(a), (0, "[]"))[1]
    r = W._sos_issues()
    return r, live
r, live = run(5); assert r is not None and len(r) == 5 and live == [], ("cache answers, comments_cut or not", live)
assert all(isinstance(l, dict) for l in r[0]["labels"]) and r[0]["comments"] == []
r, live = run(400); assert len(r) == 400 and live == [], "live reads do not grow with the ready count"
r, live = run(5, complete=False); assert len(live) == 1 and live[0][:2] == ("issue", "list"), ("incomplete cache -> one live read", live)
W.ghcache_load = lambda: None; live = []
W._gh_read = lambda *a: (live.append(a), (0, "[]"))[1]
assert W._sos_issues() == [] and len(live) == 1, "no cache -> one live read"
print("ok #4638 sos_tick issues from the cache")
