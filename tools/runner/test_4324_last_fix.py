"""#4324 Acceptance 4: the ladder's 'one last fix run, then CI decides' ends in integrate with NO model review.
Replay of the runner's own sequence: review FIX on head A at the ladder (4 runs, one proven point) -> after_review says last-fix -> the fix pushes head B ->
the runner records the gate row -> _ci_integrate(B) does NOT return rc 9 (the rc-9 path is the one that starts a re-review) and reaches the merge gates.
Also: the wiring in process_locked (gate row before the break, the FINISH row is a gate row, the escalation text is the ladder's own).
Run: python3 tools/runner/test_4324_last_fix.py"""
import inspect, os, sys, tempfile; os.environ["OREN_TEST"] = "1"; RUNS = tempfile.mkdtemp(prefix="runs-test-"); os.environ["RUNNER_RUNS"] = RUNS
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

# 4. the wiring: in process_locked the last-fix branch records the gate row for the NEW head, then breaks out to integrate (no review in between)
src = inspect.getsource(R.process_locked)
i = src.index("if lg_last_fix[0]: reviewed[\"sha\"] = head_oid(pr)")
line = src[i:src.index("\n", i)]
assert line.index('reviewed["sha"] = head_oid(pr)') < line.index("record_gate(pr, reviewed[\"sha\"]") < line.index("break"), line
assert 'if lg_finish[0]: __import__("loop_gate").record_gate(' in src, "a FINISH is a gate row, not an Opus model PASS"
assert 'escalation_text(n, _lg["points"]' in src and "red_escalation(n, reviews + [rv or verdict])" not in src[src.index("_lg = None"):src.index("kind, text, extra = parse_verdict(verdict)")], "the ladder uses its own escalation text"
assert "except Exception as e_: _lg = None" in src, "the hook's adapters are built inside the fail-open try"
assert "ask=(lambda t: hc(\"send\", \"inbox\", t, timeout=30)) if USE_HERDR else None" in inspect.getsource(R.run_pass), "no herdr = no ask = no Acceptance hold"
print("ok")
