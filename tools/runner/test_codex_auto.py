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
started, said, parked = [], [], []
def run_fix(n, model, effort): started.append((n, model, effort)); T.note_round(env, n); return 0
def tick(): return A.tick(env, run_fix, 2, infos.get, lambda i: i["step"], lambda n, t: said.append((n, t)), park=parked.append)
tick()
check(started == [(5, "m1", "high")], f"only the approved, red task with a recorded model starts, with the same model and effort: {started}")
tick(); tick(); tick()
check(len(started) == 2, f"round limit 2: {started}")
check(len(said) == 1 and said[0][0] == 5 and "2 fix rounds" in said[0][1], f"one stop comment, once: {said}")
check(parked == [5], f"#4183: the stop parks the issue (blocked + needs-orchestrator), once: {parked}")
shutil.rmtree(env.runs, ignore_errors=True)

# #4183: a fix refused before it starts (plan at 80%, failed user check, no points) counts no round; it waits REFUSE_WAIT_S instead of retrying every pass
env = Env()
T.record_approval(env, 8, "words", "m1", "high")
infos = {8: {"pr": 80, "ci_red": ["build"], "step": "merge", "sha": "aaa"}}
tries, now = [], [1000.0]
def refused_fix(n, model, effort): tries.append(n); return 1          # refused: no note_round
def tick2(): return A.tick(env, refused_fix, 2, infos.get, lambda i: i["step"], lambda n, t: None, now=lambda: now[0])
out = tick2()
check(tries == [8] and any("refused" in w and "wait" in w for _, w in out), f"a refused fix is tried once and says it waits: {tries} {out}")
tick2(); now[0] += A.REFUSE_WAIT_S - 1; tick2()
check(tries == [8], f"no retry inside the wait: {tries}")
now[0] += 2; tick2()
check(tries == [8, 8], f"after the wait it tries again: {tries}")
infos[8]["sha"] = "bbb"; tick2()
check(tries == [8, 8, 8], f"a new head ends the wait at once: {tries}")
check(A.refuse_wait(None, "aaa", 0, 10) is False and A.refuse_wait({"sha": "aaa", "at": 0}, "aaa", 5, 10) is True
      and A.refuse_wait({"sha": "aaa", "at": 0}, "aaa", 10, 10) is False and A.refuse_wait({"sha": "aaa", "at": 0}, "bbb", 5, 10) is False, "refuse_wait: same head inside the wait only")
shutil.rmtree(env.runs, ignore_errors=True)

# #4158: a fix refused because its run folder could not be removed counts a round (codex_task notes it before refusing, test_codex.py):
# no hourly wait, the round count goes up, and after FIX_ROUNDS the fixed stop comment, once
env = Env()
T.record_approval(env, 9, "words", "m1", "high")
infos = {9: {"pr": 90, "ci_red": [], "step": "fix", "sha": "ccc"}}
tries, said = [], []
def folder_refused(n, model, effort): tries.append(n); T.note_round(env, n); return 1      # as codex_task fix does on a folder that stays
def tick3(): return A.tick(env, folder_refused, 2, infos.get, lambda i: i["step"], lambda n, t: said.append((n, t)), now=lambda: 1000.0)
out = tick3()
check(T.rounds(env, 9) == 1 and any("fix round 1/2" in w for _, w in out) and not A.waitfile(env, 9).exists(), f"#4158: a refused fix counts a round: {out}")
tick3(); tick3(); tick3()
check(tries == [9, 9] and T.rounds(env, 9) == 2, f"#4158: it stops at FIX_ROUNDS, no retry every pass: {tries}")
check(len(said) == 1 and "2 fix rounds" in said[0][1], f"#4158: the fixed stop comment, once: {said}")
shutil.rmtree(env.runs, ignore_errors=True)

# #6182: the real pass: no fix round starts while Codex's hard-stop check does not pass: one alarm, no round counted; when it passes the fix starts
import types, codex_launch as L, providers as P, safety_box as B
class PassEnv(Env):
    def __init__(self): super().__init__(); self.said = []; self.say = self.said.append
env = PassEnv(); T.record_approval(env, 10, "words", "m1", "high")
R = types.SimpleNamespace(RUNS=env.runs, CFG={}, FIX_ROUNDS=2, resume_lookup=lambda n: {"pr": 100, "ci_red": [], "step": "fix", "sha": now[1]}, resume_of=lambda i: (i["step"],), alarms=[], gh=lambda *a: (1, ""))
R.tell_orchestrator = R.alarms.append
keep, runs_fix, now = (sys.modules.get("runner"), T.Env, T.main, L.hard_stops), [], [0, "a"]
def busy(): raise B.Busy("another Codex run is going: one at a time")
sys.modules["runner"], T.Env, T.main = R, lambda: env, lambda argv, env=None: runs_fix.append(argv) or 0
try:
    L.hard_stops = lambda: ["closed 1"]
    A.one_pass(); now[1] = "b"; A.one_pass()
    check(not runs_fix and T.rounds(env, 10) == 0 and len(R.alarms) == 1 and "closed 1" in R.alarms[0], f"#6182: refused twice, one alarm: {runs_fix} {R.alarms}")
    now[1] = "c"; L.hard_stops = busy; A.one_pass(); check(not runs_fix and len(R.alarms) == 1, f"#6182: its other run is going: no start, no alarm: {runs_fix}")
    now[1] = "d"; L.hard_stops = lambda: []; A.one_pass(); check([a[:2] for a in runs_fix] == [["fix", "10"]] and not P.state(env.runs).get("unsafe"), f"#6182: it passes, the fix starts: {runs_fix}")
finally:
    T.Env, T.main, L.hard_stops = keep[1:]
    if keep[0]: sys.modules["runner"] = keep[0]
    else: del sys.modules["runner"]
shutil.rmtree(env.runs, ignore_errors=True)
if fails: print("%d failed" % len(fails)); sys.exit(1)
print("ok test_codex_auto")
