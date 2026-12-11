"""#3153: the PR readers of one watchdog loop share ONE open-PR snapshot per repo; an abandoned step records its limit as its duration.
Run: python3 tools/runner/test_3153_snapshot.py"""
import os, sys, tempfile, json, time, threading
os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, runner as R
W.log = lambda m: None

calls = []
def fake_gh(*a):
    calls.append(a)
    return 0, json.dumps([{"number": 1, "isDraft": False, "title": "t", "statusCheckRollup": [], "labels": []}])
W._gh_read = fake_gh

# outside a tick every read is live (unchanged)
W._pl_read("number,isDraft"); W._pl_read("number,title")
assert len(calls) == 2, calls

# inside a tick: three readers with different fields = ONE gh read; each gets only its fields
calls.clear(); W._pr_snap_reset()
with W._between_steps():
    rc, a = W._pl_read("number,isDraft,statusCheckRollup")
    rc2, b = W._pl_read("number,title,labels")
    rc3, c = W._pl_read("number,isDraft")
assert len(calls) == 1, calls
assert (rc, rc2, rc3) == (0, 0, 0)
assert set(json.loads(a)[0]) == {"number", "isDraft", "statusCheckRollup"}, a
assert set(json.loads(b)[0]) == {"number", "title", "labels"}, b
# a new loop reads again
W._pr_snap_reset()
with W._between_steps(): W._pl_read("number")
assert len(calls) == 2, calls
# a failed read is not cached as "no PRs"
W._pr_snap_reset(); calls.clear()
W._gh_read = lambda *a: (calls.append(a), (1, ""))[1]
with W._between_steps():
    assert W._pl_read("number")[0] == 1; assert W._pl_read("number")[0] == 1
assert len(calls) >= 2, calls

# the per-repo snapshot (sos_tick's _bulk_refuse) shares the current repo's read
W._pr_snap_reset(); calls.clear()
W._gh_read = fake_gh
with W._between_steps():
    W._pl_read("number,isDraft")
    prs = W._pr_snap("", lambda *a: (_ for _ in ()).throw(AssertionError("second read")))
assert prs and prs[0]["number"] == 1 and len(calls) == 1, (prs, calls)

# an abandoned step records its limit as its duration
W._times.pop("slow_y", None); gate = threading.Event()
W.step("slow_y", lambda: gate.wait(5), limit=0.2)
assert W._times.get("slow_y") == 0.2, W._times
gate.set()
print("OK")
