"""#4422: the merge-gap step reuses one read per PR in a run (the tick memo is on), only the merge itself reads live. Run: python3 tools/runner/test_mergegap_reads.py"""
import os, sys, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, mergegap, merge, ghcache as G
W.log = lambda *a, **k: None

# 1. the step is no longer a no-memo step: repeated identical reads of one PR in a run come from memory
assert "mergegap_tick" not in W.NOMEMO_STEPS, "mergegap_tick reads live for every PR (71 gh calls, 0 memo hits)"

# 2. the memo of an earlier step never answers this run's reads; the merge call itself reads live
seen, cleared = [], []
G.memo_clear = lambda: cleared.append(1)
def fake_tick(gh, merge_fn, alarm, path, **k):
    G._TICK.nomemo = False
    seen.append(("before", getattr(G._TICK, "nomemo", False)))
    merge_fn("1"); seen.append(("after", getattr(G._TICK, "nomemo", False)))
    return []
mergegap.tick = fake_tick
W._mergegap["last"] = 0
orig = merge.merge_pr
def fake_merge(n, *a, **k): seen.append(("merge", getattr(G._TICK, "nomemo", False))); return 0, ""
merge.merge_pr = fake_merge
import importlib; importlib.reload = lambda m: m      # the test's fakes stay
W.mergegap_tick(now=10_000.0)
assert cleared, "the run starts with an empty memo"
assert ("merge", True) in seen, seen          # merge path: always live
assert ("after", False) in seen, seen         # and the flag is restored for the reads after it
print("ok #4422")
