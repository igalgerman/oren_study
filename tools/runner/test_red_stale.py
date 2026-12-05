"""#1827 (a): a PR whose head has a RED review (VERDICT: FIX, or TEST: FAIL) and no new commit for 6 h goes back to a worker by itself (a fix
resume with the RED points), once; still no new commit 6 h later -> the PR is closed and the issue goes to the orchestrator to re-split.
Fake gh / fake clock. Run: python3 tools/runner/test_red_stale.py"""
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import json, time, trust
_login = trust.login
trust.login = lambda c: _login(c) or ("igalgerman" if isinstance(c, dict) else "")
from pathlib import Path
import red_stale as RS

NOW = 1_800_000_000.0; H = 3600
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def pr(num, commit_h=7, review_h=6.5, verdict="VERDICT: FIX the build is red; add the test", draft=False, head="a" * 40, now=NOW, branch=None, test=None):
    """Head commit commit_h hours ago, its review review_h hours ago."""
    cs = [{"body": f"RED\nTEST: T0\n{verdict}", "createdAt": iso(now - review_h * H), "author": {"login": "igalgerman"}}] if verdict else []
    if test: cs.append({"body": test, "createdAt": iso(now - (review_h - .1) * H), "author": {"login": "igalgerman"}})
    return {"number": num, "headRefName": branch or f"lane/{num - 100}", "headRefOid": head, "isDraft": draft, "mergeable": "MERGEABLE", "labels": [],
            "commits": [{"committedDate": iso(now - commit_h * H)}], "comments": cs, "body": f"Fixes #{num - 100}", "state": "OPEN"}

class IO:
    def __init__(s, busy=()): s.res, s.closed, s.told, s.busy_ = [], [], [], set(busy)
    def resume(s, n, step, red, sha): s.res.append((n, step, red, sha)); return True
    def close(s, pr_, n, text): s.closed.append((pr_, n, text)); return True
    def busy(s, n): return n in s.busy_
    def tell(s, t): s.told.append(t)
st = lambda: Path(tempfile.mkdtemp(prefix="rs-")) / "red_stale.json"

# 1) RED head, 7 h without a new commit -> a fix resume with the red points, once
io, f = IO(), st()
RS.tick([pr(101)], NOW, io, f); assert len(io.res) == 1, io.res
n, step, red, sha = io.res[0]; assert (n, step, sha) == (1, "fix", "a" * 40) and "VERDICT: FIX" in red and "add the test" in red, io.res[0]
RS.tick([pr(101)], NOW + 600, io, f); assert len(io.res) == 1 and io.closed == [], "the same head is not picked up again at once"
# 2) nothing for: under 6 h, a PASS head, a draft, a lane whose issue is running (busy), a claude/* branch without Fixes, a head with no review at all
for why, row, busy in [("under 6 h", pr(102, commit_h=5), ()), ("PASS head", pr(103, verdict="VERDICT: PASS"), ()), ("draft", pr(104, draft=True), ()),
                       ("running lane", pr(105), (5,)), ("no lane issue", {**pr(106, branch="claude/x"), "body": ""}, ()), ("not reviewed", pr(107, verdict=None), ())]:
    io = IO(busy=busy); RS.tick([row], NOW, io, st()); assert io.res == [] and io.closed == [], (why, io.res)
# 3) a tester FAIL on a PASS head is red as well (the runner's own rule: resume_of)
io = IO(); RS.tick([pr(108, verdict="VERDICT: PASS", test="TEST: FAIL repro: tap the door")], NOW, io, st())
assert len(io.res) == 1 and io.res[0][1] == "fix" and "repro" in io.res[0][2], io.res
# 4) a new commit after the pickup (new head) is a new episode: no close
io, f = IO(), st(); RS.tick([pr(101)], NOW, io, f)
RS.tick([pr(101, head="b" * 40, commit_h=1, verdict=None)], NOW + 7 * H, io, f); assert io.closed == [] and len(io.res) == 1
# 5) same head still RED 6 h after the pickup (the worker pushed nothing) -> PR closed + the issue to the orchestrator, once
io, f = IO(), st(); RS.tick([pr(101)], NOW, io, f)
RS.tick([pr(101)], NOW + 5 * H, io, f); assert io.closed == []
RS.tick([pr(101)], NOW + 6.1 * H, io, f)
assert len(io.closed) == 1 and io.closed[0][:2] == (101, 1) and "re-split" in io.closed[0][2], io.closed
assert len(io.told) == 1 and "#1" in io.told[0] and "PR #101" in io.told[0] and "re-split" in io.told[0], io.told
RS.tick([pr(101)], NOW + 8 * H, io, f); assert len(io.closed) == 1 and len(io.told) == 1, "closed once"
# 6) a failed resume is retried next tick (no mark)
class Bad(IO):
    def resume(s, *a): return False
io, f = Bad(), st(); RS.tick([pr(101)], NOW, io, f); good = IO(); RS.tick([pr(101)], NOW + 60, good, f); assert len(good.res) == 1
# 7) merged / closed PRs drop out of the state
io, f = IO(), st(); RS.tick([pr(101)], NOW, io, f); RS.tick([], NOW + H, io, f); assert json.loads(f.read_text()) .get("prs", {}) == {}
assert "red_stale" in (Path(__file__).parent / "watchdog.py").read_text(encoding="utf-8")
print("ok #1827 stale RED PR goes back to a worker or is closed")
