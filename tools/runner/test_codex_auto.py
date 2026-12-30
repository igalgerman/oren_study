#!/usr/bin/env python3
"""#4156 a Codex PR is fixed by itself (review FIX, failed check, tester FAIL, conflict), same round limit as Claude, only for an approved task.
Pure decisions + the pass over approvals with fake parts. Run: python3 tools/runner/test_codex_auto.py"""
import os, shutil, sys, tempfile, time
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

# #6272: a fix run that started and pushed nothing: no round, no second Codex fix, the PR is handed to Claude once
env = Env()
T.record_approval(env, 9, "words", "m1", "high")
infos = {9: {"pr": 90, "ci_red": [], "step": "fix", "sha": "ccc"}}
tries, handed, up = [], [], [False]
def fails_fix(n, model, effort): tries.append(n); T.start_fix_mark(env, n); return 1      # as codex_task fix does: marked at the start, never cleared without a push
def handoff(n): handed.append(n); return up[0]
def tick3(**k): return A.tick(env, fails_fix, 2, infos.get, lambda i: i["step"], lambda n, t: None, handoff=handoff, now=lambda: 1000.0, **k)
tick3()
check(tries == [9] and handed == [9] and T.rounds(env, 9) == 0 and not T.handed(env, 9), f"a label write that failed: not marked as Claude's yet: {tries} {handed}")
up[0] = True; out = tick3()
check(handed == [9, 9] and T.handed(env, 9) and any("Claude" in w for _, w in out), f"the handoff is tried again and then recorded: {out}")
tick3(); tick3(); tick3()
check(tries == [9] and handed == [9, 9] and not A.waitfile(env, 9).exists(), f"one failed run, several passes: no second run_fix, no second handoff: {tries} {handed}")
T.record_approval(env, 9, "new words", "m1", "high"); check(not T.handed(env, 9), "a new approval of the owner's starts clean")
shutil.rmtree(env.runs, ignore_errors=True)

# #6272: the run's process died with no result (the mark stays, its process is gone or far past the longest run)
for what, alive, age, want in (("dead process", False, 0, [9]), ("a mark older than any run", True, A.LOCK_S + 1, [9]), ("a run going now", True, 0, [])):
    env = Env(); T.record_approval(env, 9, "words", "m1", "high"); T.start_fix_mark(env, 9); tries, handed = [], []
    A.tick(env, fails_fix, 2, infos.get, lambda i: i["step"], lambda n, t: None, handoff=lambda n: handed.append(n) or True, alive=lambda pid: alive, now=lambda: time.time() + age)
    check(handed == want and not tries, f"{what}: {handed} {tries}")
    shutil.rmtree(env.runs, ignore_errors=True)

# #6272: no fix starts from a failed check while that CI run is still going: no round, no wait, no handoff; it starts once the log can be read. A conflict does not wait.
env = Env(); T.record_approval(env, 9, "words", "m1", "high")
infos = {9: {"pr": 90, "ci_red": ["build"], "step": "merge", "sha": "ddd"}}
tries, handed, going = [], [], [True]
def ok_fix(n, model, effort): tries.append(n); T.note_round(env, n); return 0
def tick4(): return A.tick(env, ok_fix, 2, infos.get, lambda i: i["step"], lambda n, t: None, handoff=handed.append, ci_going=lambda n, pr: going[0])
tick4(); tick4()
check(not tries and not handed and T.rounds(env, 9) == 0 and not A.waitfile(env, 9).exists(), f"CI still going: nothing happens: {tries} {handed}")
going[0] = False; tick4(); check(tries == [9], f"the log is readable: the fix starts at once: {tries}")
going[0] = True; infos[9]["step"] = "resolve"; tick4(); check(tries == [9, 9], f"a conflict does not wait: {tries}")
shutil.rmtree(env.runs, ignore_errors=True)

# #6272: the handoff on the labels and the record: Claude's lane gets it, the executor does not
import types, provider_run as X, providers as P, no_lane as NL, task_trigger as TT
env = Env(); R_ = types.SimpleNamespace(RUNS=env.runs, writes=[], comments=[], ok=False)
R_.set_labels = lambda n, add=(), remove=(): R_.writes.append((n, set(add), set(remove))) or R_.ok
R_.gh = lambda *a: (R_.comments.append(a) if a[1] == "comment" else None, (0, ""))[1]
P.note_record(9, "worker", {"provider": "codex", "mode": "local", "model": "astra", "effort": "high"}, env.runs); X.begin_extra(9, env.runs)
check(X.to_claude(R_, 9) is False and not R_.comments and X.has_it(9, env.runs), "labels not written: no comment, the record stays")
R_.ok, R_.writes = True, []
check(X.to_claude(R_, 9) is True, "handed")
check(R_.writes == [(9, {"ready-for-agent"}, {NL.HAND, "in-progress"})] and not NL.no_lane({"ready-for-agent"}), f"no `hand`, a lane can take it: {R_.writes}")
check(len(R_.comments) == 1 and R_.comments[0][-1] == X.CLAUDE_TAKES, f"one fixed comment: {R_.comments}")
check(not X.has_it(9, env.runs) and not X.is_extra(9, env.runs) and P.record(9, env.runs)["implementer"]["provider"] == "claude" and P.record(9, env.runs)["moves"][0]["provider"] == "codex", "the record: Claude's now, Codex's work stays in moves")
after = [{"number": 9, "labels": [{"name": "ready-for-agent"}], "state": "OPEN", "title": "t", "body": ""}]
check(TT.taken(after, env.runs) == set() and TT.hand_pick(after, {}, 1e9) is None, "task_trigger: no `hand` task for the executor")
shutil.rmtree(env.runs, ignore_errors=True)

# #6182: the real pass: no fix round starts while Codex's hard-stop check does not pass: one alarm, no round counted; when it passes the fix starts
import types, codex_launch as L, providers as P, safety_box as B
class PassEnv(Env):
    def __init__(self):
        super().__init__()
        self.said = []
        self.say = self.said.append
        self.system = L.System()
    def ci_going(self, n, pr): return False
    def sh(self, cmd, cwd=None): return 0, '{"labels": []}'      # #6545: the handoff reads the labels: no `hand` on this task
    repo = "example/test"
env = PassEnv(); T.record_approval(env, 10, "words", "m1", "high")
R = types.SimpleNamespace(RUNS=env.runs, CFG={}, FIX_ROUNDS=2, resume_lookup=lambda n: {"pr": 100, "ci_red": [], "step": "fix", "sha": now[1]}, resume_of=lambda i: (i["step"],), pid_alive=lambda pid: True, alarms=[], gh=lambda *a: (1, ""))
R.tell_orchestrator = R.alarms.append
keep, runs_fix, now = (sys.modules.get("runner"), T.Env, T.main, L.hard_stops, L.one_at_a_time), [], [0, "a"]
def busy(): raise B.Busy("another Codex run is going: one at a time")
sys.modules["runner"], T.Env, T.main = R, lambda: env, lambda argv, env=None: runs_fix.append(argv) or 0
try:
    L.one_at_a_time = lambda system: keep[4](system, env.runs / "codex.lock")
    L.hard_stops = lambda: ["closed 1"]
    A.one_pass(); now[1] = "b"; A.one_pass()
    check(not runs_fix and T.rounds(env, 10) == 0 and len(R.alarms) == 1 and "closed 1" in R.alarms[0], f"#6182: refused twice, one alarm: {runs_fix} {R.alarms}")
    now[1] = "c"; L.hard_stops = busy; A.one_pass(); check(not runs_fix and len(R.alarms) == 1, f"#6182: its other run is going: no start, no alarm: {runs_fix}")
    now[1] = "d"; L.hard_stops = lambda: []; A.one_pass(); check([a[:2] for a in runs_fix] == [["fix", "10"]] and not P.state(env.runs).get("unsafe"), f"#6182: it passes, the fix starts: {runs_fix}")
    wrote = []; R.set_labels = lambda n, add=(), remove=(): wrote.append(n) or True      # #6272: the real pass hands a failed run's PR to Claude
    def failing(argv, env=None): runs_fix.append(argv); T.start_fix_mark(env, int(argv[1])); return 1
    T.main, now[1] = failing, "e"; A.one_pass(); A.one_pass()
    check(len(runs_fix) == 2 and wrote == [10] and T.handed(env, 10) and T.rounds(env, 10) == 0, f"#6272: one run, one handoff: {runs_fix} {wrote}")
finally:
    T.Env, T.main, L.hard_stops, L.one_at_a_time = keep[1:]
    if keep[0]: sys.modules["runner"] = keep[0]
    else: del sys.modules["runner"]
shutil.rmtree(env.runs, ignore_errors=True)

# #6372: a fix that cannot start (another Codex run is going, plan full) must not park a red PR for hours: tried again soon, after HAND_AFTER_S Claude takes it
def spell(free_at=None, green_at=None, until=3600):
    env = Env(); T.record_approval(env, 11, "words", "m1", "high")
    now, tries, handed = [1000.0], [], []
    def fix(n, model, effort):
        tries.append(now[0] - 1000)
        if free_at is None or now[0] - 1000 < free_at: return 1      # refused before it started: no mark, no round
        T.note_round(env, n); infos[11]["step"] = "review"; return 0
    infos = {11: {"pr": 110, "ci_red": [], "step": "fix", "sha": "s0"}}
    while now[0] - 1000 <= until:
        if green_at is not None: infos[11]["step"] = "review" if green_at[0] <= now[0] - 1000 < green_at[1] else "fix"
        infos[11]["sha"] = f"s{int((now[0] - 1000) // 600)}"      # main is merged into the branch every 10 min: the clock does not start over
        A.tick(env, fix, 2, infos.get, lambda i: i["step"], lambda n, t: None, now=lambda: now[0], handoff=lambda n: handed.append(now[0] - 1000) or True)
        now[0] += 60
    shutil.rmtree(env.runs, ignore_errors=True)
    return tries, handed
tries, handed = spell()
check(len(handed) == 1 and 30 * 60 <= handed[0] <= 35 * 60, f"#6372: never starts -> Claude after about 30 min, once: {handed}")
check(len(tries) >= 3 and tries[1] <= 6 * 60, f"#6372: a refused fix is tried again soon: {tries}")
tries, handed = spell(free_at=600)
check(not handed and 600 <= tries[-1] <= 900, f"#6372: the slot is free in time -> Codex fixes, no handoff: {tries} {handed}")
tries, handed = spell(green_at=(20 * 60, 25 * 60))
check(len(handed) == 1 and handed[0] >= 55 * 60, f"#6372: a PR that was not red in between starts a new clock: {handed}")

# #6372: the handoff does not wait for Codex's own one-run lock (the busy case is why it happens), but never takes a task a live run holds
held, wrote = [], []
L_keep = L.one_at_a_time
L.one_at_a_time = lambda system: busy()
try:
    env = PassEnv(); T.record_approval(env, 12, "words", "m1", "high")
    R12 = types.SimpleNamespace(pid_alive=lambda pid: True, set_labels=lambda n, add=(), remove=(): wrote.append(n) or True, gh=lambda *a: (0, ""), RUNS=env.runs)
    A.claim_file = T._hand_file(env.runs, 12); A.claim_file.write_text('{"issue": 12, "pid": 4}', encoding="utf-8")
    check(A.hand_over(env, 12, R12) is False and not wrote, f"#6372: a live run on this task: no handoff: {wrote}")
    A.claim_file.unlink()
    check(A.hand_over(env, 12, R12) is True and wrote == [12], f"#6372: another task's run is going: this one is handed over: {wrote}")
finally: L.one_at_a_time = L_keep
shutil.rmtree(env.runs, ignore_errors=True)
if fails: print("%d failed" % len(fails)); sys.exit(1)
print("ok test_codex_auto")
