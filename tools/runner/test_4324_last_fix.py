"""#4324 Acceptance 4: the ladder's 'one last fix run, then CI decides' ends in integrate with NO model review.
Replay of the runner's own sequence: review FIX on head A at the ladder (4 runs, one proven point) -> after_review says last-fix -> the fix pushes head B ->
the runner records the gate row -> _ci_integrate(B) does NOT return rc 9 (the rc-9 path is the one that starts a re-review) and reaches the merge gates.
Also the runner's hook helpers, by behaviour (no source text): the last-fix head is read LIVE (a stale cached head gets no row; an empty read writes none),
a FINISH logs the real review then the gate row, the after-review hook is fail-open, no inbox = no ask.
Run: python3 tools/runner/test_4324_last_fix.py"""
import os, sys, tempfile; os.environ["OREN_TEST"] = "1"; RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = RUNS
os.environ["HYGIENE_LOOP_GATE"] = "on"
sys.argv.append("--dry-run"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import review_log as L, loop_gate as LG, runner as R
A, B = "a" * 40, "b" * 40
R.RUNS = type(R.RUNS)(RUNS)

# 1. the ladder: 4 runs, ONE proven blocking point -> last-fix with that exact list
ad = {"runs_done": lambda: 4, "own_pass": lambda: False, "red_checks": lambda: [], "exists": lambda p, l: True, "comment": lambda t: None, "stat": lambda ev, **kw: None, "last_fix_used": False}
L.record(77, A, "opus", "high", "review", "fix", RUNS)
out = LG.after_review(5, 77, "VERDICT: FIX tools/runner/x.py:3 the guard never fires", "rv", "ordinary", ad, RUNS)
assert out and out["action"] == "last-fix", out
LG.mark_last_fix(5, RUNS)

# 2. WITHOUT the gate row the fix head B has no PASS: _ci_integrate = rc 9 (today's bug: process() re-reviews)
calls = []
R.carry_main_moves = lambda pr, br, wt, sha, log=None: sha
R.merge_ok_wait = lambda *a, **k: calls.append("wait")
rc, _ = R._ci_integrate(5, "wt", None, None, B, 77, "lane/5")
assert rc == 9 and calls == [], (rc, calls)

# 3. WITH the row the runner writes after the last fix: covered, so no rc 9 and the merge gates are reached; it is no model PASS (the approver still looks first)
assert LG.record_gate(77, B, 5, RUNS)
try: R._ci_integrate(5, "wt", None, None, B, 77, "lane/5")
except Exception: pass
assert calls == ["wait"], calls
assert not L.opus_pass(77, B, RUNS) and L.pass_on_head(77, B, RUNS) == "" and L.head_covered(77, B, RUNS)

# 4. the last-fix helper reads the NEW head live: a stale cached head (the old one, up to 180 s after the push, #4032) never gets the row
C, D = "c" * 40, "d" * 40
R.head_oid = lambda pr: A                     # the cache still says the old head
R.head_oid_live = lambda pr: C                # the live read sees the pushed one
rev = {"sha": A}
assert R.loop_gate_last_fix(5, 77, rev, None) == C and rev["sha"] == C
assert L.head_covered(77, C, RUNS) and not [r for r in L.rows(RUNS) if r.get("head") == A and r.get("kind") == "gate"], "the gate row is on the live head, never the stale one"
R.head_oid_live = lambda pr: ""               # an empty read: no row at all (the merge path reviews it, as today)
before = len(L.rows(RUNS)); rev = {"sha": A}
assert R.loop_gate_last_fix(5, 77, rev, None) == "" and len(L.rows(RUNS)) == before and rev["sha"] == A

# 5. a FINISH logs the review that really ran (FIX, model, effort) and then the gate row: covered, no model PASS
R.TOKENS[(5, "reviewer")] = {"input": 3, "output": 2, "cache_read": 1}
assert R.loop_gate_finish_rows(78, D, 5, {"model": "opus", "effort": "high"})
rs = [r for r in L.rows(RUNS) if r.get("pr") == 78]
assert [(r["kind"], r["verdict"]) for r in rs] == [("review", "fix"), ("gate", "pass")] and rs[0]["model"] == "opus" and rs[0]["effort"] == "high" and rs[0].get("tokens"), rs
assert L.head_covered(78, D, RUNS) and not L.opus_pass(78, D, RUNS)
assert R.loop_gate_finish_rows(79, D, 5, {}) and [r["kind"] for r in L.rows(RUNS) if r.get("pr") == 79] == ["gate"], "no model ran = only the gate row"

# 6. the after-review hook is fail-open: an adapter that raises = None (the runner acts as today)
R.loop_gate_git = lambda *a: (lambda a: (1, ""))
def boom(*a, **k): raise RuntimeError("adapter broke")
R.loop_gate_ad = boom
assert R.loop_gate_after(5, 77, "VERDICT: FIX tools/runner/x.py:3 y", "rv", {"labels": []}, A, "wt", "lane", None) is None

# 7. no herdr = no inbox = no ask (so the Acceptance gate never holds); the group ignores the task's own in-progress label
R.USE_HERDR = False; assert R.lg_ask() is None
R.USE_HERDR = True; assert callable(R.lg_ask())
assert R.lg_group({"labels": ["in-progress", "pack"]}) == R.lg_group({"labels": ["pack"]})
print("ok")
