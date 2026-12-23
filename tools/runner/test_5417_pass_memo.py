"""#5417: (1) one runner pass reads the same list once (the 90 s memo); a write drops it; live-only reads stay live; outside a pass nothing is memoised.
(2) a step skipped for the time limit says 'time limit', not 'read refused'. Run: python3 tools/runner/test_5417_pass_memo.py"""
import os, sys, tempfile; os.environ["OREN_TEST"] = "1"; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-")
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner as R, ghcache, reason, runner_spent as SP, journal_events as JE
LOG = []; R.log_line = LOG.append

# --- 1. the memo of one pass: count the reads that reach GitHub
CALLS = []
ghcache._call = lambda cmd, raw, *a, **k: (CALLS.append(list(cmd)), (0, "[]"))[1]
LIST = ["gh", "pr", "list", "--repo", R.REPO, "--state", "open", "--limit", "100", "--json", "number,headRefName,body"]
GAME_LIST = ["gh", "pr", "list", "--repo", "o/game", "--state", "open", "--limit", "100", "--json", "number,headRefName,body"]
def read(cmd=LIST): return ghcache.call(cmd, lambda: (0, "[]"))
def n(): return len(CALLS)

def a_pass():
    for _ in range(5): read(); read(GAME_LIST)
    assert n() == 2, f"one pass reads each list once, read {n()}: {CALLS}"
    ghcache.call(["gh", "issue", "edit", "7", "--add-label", "in-progress"], lambda: (0, ""))      # a write
    read(); assert n() == 4, f"a write invalidates the list: {CALLS}"
    R.issue_close_live(7); R.issue_close_live(7)
    assert n() == 6, f"a live-only read is never memoised: {CALLS}"
    R.issue_closed_live(7, False); R.issue_closed_live(7, False)
    assert n() == 8, f"a live-only read is never memoised: {CALLS}"
    return 0
assert R.one_pass(a_pass) == 0

# outside a pass nothing is memoised, and the next pass starts with fresh reads
CALLS.clear(); read(); read(); assert n() == 2, "outside a pass nothing is memoised"
CALLS.clear(); R.one_pass(lambda: (read(), 0)[1]); R.one_pass(lambda: (read(), 0)[1]); assert n() == 2, f"each pass starts fresh: {CALLS}"

# --- 2. a time-limited step says 'time limit'; a refused read still says 'read refused'
def classify(**kw): return reason.classify({"lanes": 2}, 1, dict(R.REFUSED), list(R.SKIPPED), "", "", "", False, False, busy=0, **kw)
def reset(): R.SKIPPED.clear(); R.TIMED.clear(); R.REFUSED.clear(); LOG.clear()

reset(); SP.START_CHECK_S = 0
f = R.refuse_safe("start-checks", lambda k: False)
assert f(2), "no time left: not started this pass"
rs = classify(timed=list(R.TIMED))
assert rs["code"] == "TIME-LIMIT" and "start-checks skipped (time limit)" in rs["text"] and "refused" not in rs["text"], rs
why = R._refuse_why({"number": 2, "labels": []}, lambda k: False, f, {})
assert "time limit" in why and "budget spent" not in why, why
assert JE.PASS_WHY["TIME-LIMIT"] == "no start"

reset(); SP.START_CHECK_S = 150
def refused_read(k): raise R.remote.ReadRefused("GitHub read refused: x")
f = R.refuse_safe("start-checks", refused_read); assert f(3)
rs = classify(timed=list(R.TIMED))
assert rs["code"] == "GH-REFUSED" and "start-checks skipped (GitHub read refused)" in rs["text"] and "time limit" not in rs["text"], rs

# both in one pass: each step carries its own words
reset(); R.skip_step("open-pr", R.remote.ReadRefused("x")); SP.time_limit("resume", 0)()
rs = classify(timed=list(R.TIMED))
assert rs["code"] == "GH-REFUSED" and "open-pr skipped (GitHub read refused)" in rs["text"] and "resume skipped (time limit)" in rs["text"], rs
assert "timed=list(TIMED)" in open(R.__file__, encoding="utf-8").read(), "the pass hands the timed steps to reason.classify"
print("test_5417_pass_memo OK")
