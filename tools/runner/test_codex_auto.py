#!/usr/bin/env python3
"""#4156 a Codex PR is fixed by itself (review FIX, failed check, tester FAIL, conflict), same round limit as Claude, only for an approved task.
Pure decisions + the pass over approvals with fake parts. Run: python3 tools/runner/test_codex_auto.py"""
import os, shutil, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import codex_auto as A, codex_task as T

fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)

# what starts a fix (same causes as Claude's resume_step / fix_due)
check(A.why_fix("fix", []) == "review FIX or tester FAIL", "review FIX / tester FAIL starts the fix")
check(A.why_fix("resolve", []) == "conflict", "a conflict starts it")
check(A.why_fix("merge", ["build"]) == "failed check" and A.why_fix("review", ["x"]) == "failed check", "a failed check starts it")
check(A.why_fix("merge", []) == "" and A.why_fix("review", []) == "" and A.why_fix("", []) == "", "green / waiting: nothing")
# the round limit: below it a fix, at it a stop (FIX_ROUNDS = 2), nothing when nothing is red
check([A.next_step("conflict", d, 2) for d in (0, 1, 2, 3)] == ["fix", "fix", "stop", "stop"], "two rounds, then stop")
check(A.next_step("", 0, 2) == "none", "no reason, no fix")

# the pass
class Env:
    def __init__(self): self.runs = Path(tempfile.mkdtemp(prefix="codex-auto-"))
env = Env()
T.record_approval(env, 5, "words", "m1", "high")          # approved with model + effort
T.record_approval(env, 6, "words")                         # approved before the model was recorded: by hand only
T.record_approval(env, 7, "words", "m1", "low")            # approved, PR green
infos = {5: {"pr": 50, "ci_red": [], "step": "fix"}, 6: {"pr": 60, "ci_red": [], "step": "fix"}, 7: {"pr": 70, "ci_red": [], "step": "merge"}}
started, said = [], []
def run_fix(n, model, effort): started.append((n, model, effort)); T.note_round(env, n); return 0
def tick(): return A.tick(env, run_fix, 2, infos.get, lambda i: i["step"], lambda n, t: said.append((n, t)))
tick()
check(started == [(5, "m1", "high")], f"only the approved, red task with a recorded model starts, with the same model and effort: {started}")
tick(); tick(); tick()
check(len(started) == 2, f"round limit 2: {started}")
check(len(said) == 1 and said[0][0] == 5 and "2 fix rounds" in said[0][1], f"one stop comment, once: {said}")
shutil.rmtree(env.runs, ignore_errors=True)
if fails: print("%d failed" % len(fails)); sys.exit(1)
print("ok test_codex_auto")
