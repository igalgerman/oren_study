#!/usr/bin/env python3
"""#4181 a Codex game PR that needs T2+ gets the tester like any other PR (started by the Codex pass, once per head); T0/T1, red, already-tested and unapproved PRs do not.
Run: python3 tools/runner/test_4181_codex_tester.py"""
import os, shutil, sys, tempfile
from pathlib import Path
os.environ["OREN_TEST"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import codex_auto as A, codex_task as T

fails = []
def check(c, m):
    if not c: fails.append(m); print("FAIL", m)

class Env:
    def __init__(self): self.runs = Path(tempfile.mkdtemp(prefix="codex-tester-"))
env = Env()
for n in (1, 2, 3, 4, 5, 6): T.record_approval(env, n, "words", "m1", "high")
T.record_approval(env, 8, "words")                        # approved before the model was recorded: the tester does not need the model
H = "a" * 40
def info(pr, step="merge", test="none-yet", ci=(), sha=H, review="VERDICT: PASS\nTEST: T2"):
    return {"pr": pr, "step": step, "ci_red": list(ci), "sha": sha, "review": review, "test": "" if test == "none-yet" else test}
infos = {1: info(10),                                         # reviewed PASS, T2, no tester result yet: starts
         2: info(20, review="VERDICT: PASS\nTEST: T1"),       # T1: CI only, no tester
         3: info(30, test="TEST: PASS"),                      # already tested
         4: info(40, ci=["build"]),                           # a red check: the fix path, not the tester
         5: info(50, step="review"),                          # not reviewed yet
         6: info(60, step="fix"),                             # review FIX / tester FAIL: the fix path
         8: info(80)}                                         # no model recorded: still tested
levels = {1: "T2", 2: "T1", 3: "T2", 4: "T2", 5: "T2", 6: "T2", 8: "T3"}
started, fixes, running = [], [], set()
def run_fix(n, model, effort): fixes.append(n); T.note_round(env, n); return 0
def run_test(n, pr, level, head):
    if (pr, head) in running: return A.HELD
    started.append((n, pr, level))
    running.add((pr, head))
    return 0
def tick(rt=run_test):
    return A.tick(env, run_fix, 2, infos.get, lambda i: i["step"], lambda n, t: None, run_test=rt, level_of=lambda i: levels[next(k for k, v in infos.items() if v is i)])
out = tick()
check(started == [(1, 10, "T2"), (8, 80, "T3")], f"only a reviewed, green, T2+ head without a TEST line gets the tester: {started}")
check(any("tester" in w for _, w in out), f"the pass reports the tester start: {out}")
tick(); tick()
check(len(started) == 2, f"once per head, not again on the next passes: {started}")
infos[1] = info(10, sha="b" * 40)                           # a new head (after a fix) is tested again
tick()
check(started[-1] == (1, 10, "T2") and len(started) == 3, f"a new head gets its own tester: {started}")
# a start that failed is retried on the next pass (the head is not marked)
infos[8] = info(80, sha="c" * 40); n0 = len(started)
tick(lambda n, pr, level, head: 2); check(len(started) == n0, "a failed start is not recorded as a start")
tick(); check(started[-1] == (8, 80, "T3"), "...and is tried again")
# the old pass (no run_test) is unchanged
started.clear(); A.tick(env, run_fix, 2, infos.get, lambda i: i["step"], lambda n, t: None); check(started == [], "no run_test: no tester start")
shutil.rmtree(env.runs, ignore_errors=True)
if fails: print("%d failed" % len(fails)); sys.exit(1)
print("ok test_4181_codex_tester")
