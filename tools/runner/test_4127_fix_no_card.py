"""#4127: a head whose last real review is FIX (on it or an earlier head) never reaches the owner card or the merge approver without a new review.
Replay: review FIX, a fix round that changes only a test, then the merge step: no card, no approver, rc 9 (process() re-reviews the head).
Run: python3 tools/runner/test_4127_fix_no_card.py"""
import os, sys, tempfile; os.environ["OREN_TEST"] = "1"; RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = RUNS
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import review_log as L, runner as R
A, B, C = "a" * 40, "b" * 40, "c" * 40

# 1. the log: FIX on A, nothing on B (test-only fix round) -> B is not covered; a PASS on B covers it; unlogged PRs are unknown (covered)
assert L.head_covered(7, A, RUNS)                                   # no rows at all: unknown, old path
L.record(7, A, "opus", "high", "review", "fix", RUNS)
assert not L.head_covered(7, A, RUNS) and not L.head_covered(7, B, RUNS)
L.record(7, B, "opus", "high", "rereview", "pass", RUNS)
assert L.head_covered(7, B, RUNS) and not L.head_covered(7, C, RUNS)
L.record(8, A, "opus", "high", "review", "fix", RUNS); L.record(8, B, "opus", "high", "review", "pass", RUNS); L.record(8, B, "opus", "high", "rereview", "fix", RUNS)
assert not L.head_covered(8, B, RUNS)                               # the last real verdict of the head is FIX: not covered even with an earlier PASS
L.record(9, A, "opus", "high", "review", "purple", RUNS)
assert L.head_covered(9, A, RUNS)                                   # PURPLE merge-safe: merge now, the question is already asked

# 2. the merge step: replay FIX -> test-only commit -> _ci_integrate: rc 9, no owner card, no approver
calls = []
R.carry_main_moves = lambda pr, br, wt, sha, log=None: sha
R.merge_ok_wait = lambda *a, **k: calls.append("wait")
R.MERGE_OK_POST = lambda *a, **k: calls.append("card")
R.APPROVER_ASK = lambda *a, **k: calls.append("approver")
R.RUNS = type(R.RUNS)(RUNS)
# PR 107: FIX on A, B is the test-only head
L.record(107, A, "opus", "high", "review", "fix", RUNS)
rc, out = R._ci_integrate(5, "wt", None, None, B, 107, "lane/5")
assert rc == 9 and calls == [], (rc, out, calls)
# 3. PURPLE merge-safe head reaches merge_ok_wait (no rc 9, no second question)
L.record(109, A, "opus", "high", "review", "purple", RUNS)
try: R._ci_integrate(5, "wt", None, None, A, 109, "lane/5")
except Exception: pass
assert calls == ["wait"], calls

# 4. rereview_base: a FIX baseline gives a full-review prompt, a PASS baseline a delta prompt
L.record(110, A, "opus", "high", "review", "fix", RUNS); L.record(110, B, "opus", "high", "review", "pass", RUNS)
assert R.rereview_base(5, 110, A) == "" and R.rereview_base(5, 110, B) == B
full = R.rereview_prompt(5, 110, R.rereview_base(5, 110, A), C, None)
assert "no earlier reviewed head was recorded" in full and "quick re-review" not in full
print("ok")
