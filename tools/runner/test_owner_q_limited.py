"""#3632: inside a watchdog tick a GraphQL-limited owner_q.comments read skips at once (no gh call, no sleep) instead of spending the budget again.
Run: python3 tools/runner/test_owner_q_limited.py"""
import os, sys, tempfile, time; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import owner_q as OQ, ghcache, json

calls, slept = [], []
OQ.READ_SLEEP = lambda s: slept.append(s)
OQ.repo_now = lambda: "o/r"
OQ._cached = lambda n: None
def fake_gh(*a, **k): calls.append(a); return 1, "API rate limit exceeded for graphql"

# limited for GraphQL (app and owner) -> in a tick: zero gh calls, no sleep, None with a reason
ghcache.reset_wait = lambda now=None: 60
ghcache._TICK.cap = 60
try:
    why = []
    assert OQ.comments(5, fake_gh, why) is None
    assert not calls, f"a limited tick read must not call gh: {calls}"
    assert not slept
    assert why and "limited" in why[0], why
finally: ghcache._TICK.cap = None

# not limited -> the read goes out (and in a tick a refused answer is not retried with sleeps)
ghcache.reset_wait = lambda now=None: 0
ghcache._TICK.cap = 60
try:
    calls.clear(); OQ.comments(5, fake_gh)
    assert len(calls) == 1 and not slept, (calls, slept)
finally: ghcache._TICK.cap = None
print("ok")
