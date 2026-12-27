"""#3949: the slow pattern (many sequential gh processes for unchanged data inside a watchdog tick) fails here.
Run: python3 tools/runner/test_gh_memo.py"""
import os, tempfile, sys, json; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import watchdog as W, runner as R, ghcache as G, pr_list as PL
logs = []; W.log = logs.append

# 1. ghcache: a tick read repeats from memory for MEMO_S; a write clears; nomemo and no-tick always read live
n = {"c": 0}
def raw(): n["c"] += 1; return 0, '[{"number":1}]'
cmd = ["gh", "pr", "list", "--state", "closed", "--json", "number"]      # not an open list: that one is also shared on disk (#5777, test_repeat_reads.py)
G._TICK.cap = 30; G._TICK.nomemo = False; G.memo_clear()
for i in range(5): assert G.call(cmd, raw, now=1000.0 + i)[0] == 0
assert n["c"] == 1, f"5 identical tick reads must start ONE gh, started {n['c']}"
G.call(cmd, raw, now=1100.0); assert n["c"] == 2, "an answer older than MEMO_S is read again"
G.call(["gh", "issue", "comment", "5", "--body", "x"], lambda: (0, ""), now=1101.0)
G.call(cmd, raw, now=1102.0); assert n["c"] == 3, "a write clears the memo"
G._TICK.nomemo = True; G.call(cmd, raw, now=1103.0); G.call(cmd, raw, now=1104.0); assert n["c"] == 5, "merge-path steps read live"
G._TICK.nomemo = False; G._TICK.cap = None; G.memo_clear()
G.call(cmd, raw, now=2000.0); G.call(cmd, raw, now=2001.0); assert n["c"] == 7, "outside a tick nothing is memoised"
G.memo_clear()
fails = lambda: (1, "boom"); m = {"c": 0}
G._TICK.cap = 30
def bad(): m["c"] += 1; return 1, "boom"
G.call(cmd, bad, now=3000.0); G.call(cmd, bad, now=3001.0); assert m["c"] >= 2, "a failed read is never memoised"
G._TICK.cap = None; G.memo_clear()

# 2. pr_list: 20 open PRs unchanged between two loops -> the second loop starts no `gh pr view`
calls = []
PRS = [{"number": i, "updatedAt": "T1", "headRefOid": "h%d" % i} for i in range(1, 21)]
def gh(*a):
    calls.append(a)
    if a[:2] == ("pr", "list"): return 0, json.dumps(PRS)
    if a[:2] == ("pr", "view"): return 0, json.dumps({"comments": [], "files": []})
    raise AssertionError(a)
F = "number,updatedAt,headRefOid,comments,files"
PL._heavy.clear(); PL._small["until"] = 1e12   # the small form (what 100 real PRs always get)
r1 = PL.read(gh, F, now=100.0, reuse_s=90); views1 = sum(1 for c in calls if c[1] == "view"); assert views1 == 20, views1
calls.clear(); r2 = PL.read(gh, F, now=130.0, reuse_s=90)
assert sum(1 for c in calls if c[1] == "view") == 0 and all("comments" in p for p in r2), "unchanged PRs: no view"
PRS[3] = {**PRS[3], "updatedAt": "T2"}; calls.clear(); PL.read(gh, F, now=140.0, reuse_s=90)
assert [c[2] for c in calls if c[1] == "view"] == ["4"], "only the changed PR is read again"
calls.clear(); PL.read(gh, F, now=400.0, reuse_s=90); assert sum(1 for c in calls if c[1] == "view") == PL.REFILL_MAX, "older than reuse_s: a bounded part is read again (#5930)"
calls.clear(); PL.read(gh, F, now=401.0); assert sum(1 for c in calls if c[1] == "view") == 20, "reuse_s=0 (merge path): always live"

# 3. a step counts its real gh calls and memo hits, and logs them when slow
W.STEP_SLOW_S = -1; G._MEMO.clear()
def two():
    G.call(cmd, raw, now=None); G.call(cmd, raw, now=None)
n["c"] = 0; W.step("count_x", two)
assert W._gh_counts["count_x"].get("memo") == 1, W._gh_counts
assert any("count_x" in l and "memo hits 1" in l for l in logs), logs
print("ok")
