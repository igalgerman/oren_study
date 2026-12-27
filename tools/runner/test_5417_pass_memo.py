"""#5417: (1) one runner pass reads the same list once (the 90 s memo); a write drops it; live-only reads stay live; outside a pass nothing is memoised.
(2) a step skipped for the time limit says 'time limit', not 'read refused'.
(3) the time limit counts checking time only; (4) the branch list and (5) the open PR list are read once for all issues of the pass. Run: python3 tools/runner/test_5417_pass_memo.py"""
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
# --- 3. the time limit counts the time spent CHECKING, not what the pass does between two checks (the look-ups and starts before a lane refill)
reset(); SP.START_CHECK_S = 150; clock = [0.0]; SP._clock = lambda: clock[0]
def cost(s):
    def check(k): clock[0] += s; return False
    return check
f = R.refuse_safe("start-checks", cost(1))
assert not f(1); clock[0] += 400                       # the pass does other work here
assert not f(2) and not R.TIMED, f"a later pick is still checked: {R.REFUSED}"
look = R.timed_lookup("resume", cost(1)); look(1); clock[0] += 400; assert look(2) is False, "the resume look-ups are not skipped either"
f = R.refuse_safe("start-checks", cost(80))
assert not f(1) and not f(2) and f(3) and R.REFUSED[3] == "time-limit", "slow checks still hit the limit"

# --- 4. the branch list is one list: read once per pass for every issue (was two `git ls-remote` per issue and per check)
GIT = []
def git(args, timeout=60):
    GIT.append(list(args))
    if args[0] != "ls-remote": return 0, "2026-12-23T10:00:00+00:00"
    refs = ["refs/heads/lane/7", "refs/heads/claude/github-issue-8-x", "refs/heads/lane/80"]
    pre = args[3].rstrip("*") if len(args) > 3 else ""
    return 0, "".join(f"sha\t{r}\n" for r in refs if r.startswith(pre))
R.remote.git_run = git
def names(k): return [b for b, _ in R.remote.branch_dates(k)]
def lists(): return sum(a[0] == "ls-remote" for a in GIT)
outside = [names(7), names(8), names(9)]; assert lists() == 6, "outside a pass: as before"
def a_pass():
    GIT.clear(); assert [names(7), names(8), names(9)] == outside == [["lane/7"], ["lane/80", "claude/github-issue-8-x"], []], outside      # lane/8* also lists lane/80, as git did (fresh_branch drops it)
    names(7); assert lists() == 1, f"one pass reads the branch list once: {GIT}"
    ghcache.call(["gh", "issue", "edit", "7", "--add-label", "x"], lambda: (0, "")); names(7); assert lists() == 2, "a write invalidates it"
    ghcache._TICK.nomemo = True; names(7); names(7); ghcache._TICK.nomemo = False; assert lists() == 6, "a live-only read stays live"
    return 0
R.one_pass(a_pass)

# --- 5. an issue's `--head lane/<n>` PR list is part of the open PR list: no own read when that (complete) list has no such PR
import json
OPEN = []
READS = []
def gh(cmd):
    path = cmd[2]; READS.append(path)
    if "/issues/" in path: return 0, "[]" if "comments" in path else "{}"
    rows = [r for r in OPEN if "head=" not in path or path.split("head=")[1].split("&")[0].endswith(r["head"]["ref"].replace("/", "%2F"))]
    return 0, json.dumps(rows)
def pr(num, ref): return {"number": num, "state": "open", "head": {"ref": ref, "repo": {"full_name": R.REPO}}, "base": {"repo": {"full_name": R.REPO}}, "body": ""}
def heads(): return [p for p in READS if "head=" in p]
def find(k): return R.remote.find_pr_repo(k, gh, line="", repo=R.REPO)[0]
def a_pass():
    OPEN[:] = [pr(1, "lane/7")]
    assert find(8) is None and find(9) is None and not heads(), f"no per-issue read: {heads()}"
    assert find(7)["number"] == 1 and not heads(), "#5777: an issue with a lane PR is found in the complete open list, no own read"
    OPEN[:] = [pr(100 + i, f"x/{i}") for i in range(100)] + [pr(1, "lane/7")]; READS.clear()
    find(8); assert len(heads()) == 1, "a full list may be cut: ask by branch"
    return 0
R.one_pass(a_pass)
READS.clear(); OPEN.clear(); find(8); assert len(heads()) == 1, "outside a pass: as before"
print("test_5417_pass_memo OK")
