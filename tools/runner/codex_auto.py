#!/usr/bin/env python3
"""#4156 For approved PRs still owned by Codex, a review FIX, a failed check, a failed tester run or a conflict starts `codex_task fix`.
#6545: after delivery releases a Codex-owned hand claim, the normal lane takes the next step.
The fix uses the same model and effort as the approved run, within the plan limits of #4152 (codex_task refuses at 80%), at most FIX_ROUNDS rounds (the runner's number).
Only an approved task (the owner's words of its first `run`) is ever touched; nothing here starts a new task. docs/agents/codex.md.
#6272: a fix run that started and pushed nothing is no round, and Codex starts no other one on that task: provider_run.to_claude hands the PR to a Claude lane.
  tick(env, run_fix)  one pass over the approved tasks; run_fix(n, model, effort) -> exit code of codex_task fix. Pure decisions in why_fix / next_step."""
import json, os, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

def why_fix(step, ci_red):
    """pure: the resume step of the PR head (runner.resume_of) + its red checks -> what starts the fix, '' = nothing to fix."""
    if step == "resolve": return "conflict"
    if step == "fix": return "review FIX or tester FAIL"
    return "failed check" if ci_red else ""

def next_step(reason, done, limit):
    """pure -> 'fix' | 'stop' | 'none': the same round limit as Claude (`limit` fix rounds, then it waits for the orchestrator)."""
    if not reason: return "none"
    return "fix" if done < limit else "stop"

def stopped_file(env, n): return Path(env.runs) / f"fixstop-{n}.json"

def waitfile(env, n): return Path(env.runs) / f"fixwait-{n}.json"

REFUSE_WAIT_S = 5 * 60      # #4183: a fix refused before it starts (plan at 80%, another run going, failed user check, no points) counts no round; the next try waits this long
HAND_AFTER_S = 30 * 60      # #6372: still refused after this long = the red PR goes to a Claude lane (waiting an hour per try left such PRs for hours)

def refuse_wait(rec, sha, now, wait):
    """pure (#4183): True while a refused fix of this same head waits; a new head or the end of the wait tries again."""
    return bool(rec) and rec.get("sha") == sha and now - float(rec.get("at", 0)) < wait

def tester_due(info, step, level):
    """pure (#4181): a Codex PR needs the tester when its head is reviewed PASS (resume step merge), no check is red, the head has no TEST line yet, the level is T2+ and no tester was started for it."""
    import tester
    return step == "merge" and not info.get("ci_red") and tester.parse_result(info.get("test"))[0] == "none" and tester.needs_test(level) and bool(info.get("sha"))

HELD = 75      # run_test: a hold, existing result or running tester needs no start

def tick(env, run_fix, limit, info_of, step_of, comment, run_test=None, level_of=None, park=None, now=time.time, handoff=None, alive=None, ci_going=None, ci_waits=None):
    """One pass. info_of(n) -> the open PR's resume info or None; step_of(info) -> its resume step; comment(n, text) posts the fixed words.
    #4181: run_test(n, pr, level, head) -> exit code starts the tester session of a game PR (as a runner lane does for a Claude PR); level_of(info) -> T0..T3 (the one level rule, tester.effective_level).
    #6272: handoff(n) -> True once the PR is Claude's; alive(pid) says whether a marked fix run still lives; ci_going(n, pr) holds a fix from a failed check.
    #4183: park(n) labels the issue blocked + needs-orchestrator at the stop (as Claude's flow); now() is the clock of the refused-fix wait.
    #6372: a fix refused for HAND_AFTER_S is handed to Claude (handoff). The clock runs while the PR stays red, also over new heads.
    ci_waits(n, info, reason) defers model work while shared CI failures are held or being refreshed.
    -> [(n, what)] of what happened, for the log."""
    import codex_task as T
    out = []
    if alive is None: from runner import pid_alive as alive
    def give(n, why="the fix run pushed nothing"):
        if handoff and handoff(n): T.note_handed(env, n); waitfile(env, n).unlink(missing_ok=True); out.append((n, f"{why}: Claude takes over the PR"))
        else: T.end_fix_mark(env, n)      # not handed yet: the run is over, the next pass tries again
    for f in sorted(Path(env.runs).glob("approved-*.json")):
        try: n = int(f.stem.split("-", 1)[1])
        except ValueError: continue
        if T.handed(env, n): continue      # #6272: a lane's now: no Codex fix, no tester from here
        a = T.approval(env, n)
        info = info_of(n)
        if info and (mark := T.fix_mark(env, n)):
            if now() - mark.get("at", 0) > LOCK_S or not alive(mark.get("pid")): give(n)      # else: that run is going
            continue
        if not info: continue      # no open ready PR
        step = step_of(info)
        reason = why_fix(step, info.get("ci_red"))
        if ci_waits and ci_waits(n, info, reason): continue
        if run_test and level_of:
            level = level_of(info)
            if tester_due(info, step, level):
                rc = run_test(n, info.get("pr"), level, info["sha"])
                out.append((n, f"tester {level} for PR #{info.get('pr')}: " + ("started" if rc == 0 else "waits" if rc == HELD else f"start failed ({rc})")))
        if not a.get("model") or not a.get("effort"): continue      # approved before the model was recorded: by hand
        act = next_step(reason, T.rounds(env, n), limit)
        if act == "fix":
            if reason != "conflict" and ci_going and ci_going(n, info.get("pr")): continue      # #6272: nothing to read yet: no round, no wait
            try: rec = json.loads(waitfile(env, n).read_text(encoding="utf-8"))
            except (OSError, ValueError): rec = None
            if refuse_wait(rec, info.get("sha"), now(), REFUSE_WAIT_S): continue
            before = T.rounds(env, n)
            rc = run_fix(n, a['model'], a['effort'])
            if T.parked_nothing(env, n): out.append((n, "nothing left to change: waits for a decision")); continue      # #6755
            if (mark := T.fix_mark(env, n)) and mark.get("pid") == os.getpid(): give(n)      # #6272: it started and pushed nothing
            elif rc != 0 and T.rounds(env, n) == before:      # refused before it started: no round, so wait instead of retrying every pass
                since = float((rec or {}).get("since") or now())
                waitfile(env, n).write_text(json.dumps({"issue": n, "sha": info.get("sha"), "at": now(), "since": since}), encoding="utf-8")
                if handoff and now() - since >= HAND_AFTER_S: give(n, f"no fix could start for {HAND_AFTER_S // 60} min")      # #6372
                else: out.append((n, f"fix refused before it started ({rc}); waits {REFUSE_WAIT_S // 60} min or a new head"))
            else:
                waitfile(env, n).unlink(missing_ok=True)
                out.append((n, f"fix round {before + 1}/{limit}: {rc}"))
        elif act == "none": waitfile(env, n).unlink(missing_ok=True)      # #6372: not red: the next refusal starts a new clock
        elif act == "stop" and not stopped_file(env, n).exists():
            stopped_file(env, n).write_text(json.dumps({"issue": n, "at": time.time()}), encoding="utf-8")
            comment(n, f"Runner: the Codex PR is still red after {limit} fix rounds; the orchestrator takes it from here.")
            if park: park(n)
            out.append((n, "stop"))
    return out

LOCK_S = 70 * 60      # a fix run lasts at most 60 min (codex_task --minutes): one pass at a time

def run_tick():
    """The watchdog's step: starts ONE detached pass (a fix run is long; the step must not block the loop). No approved Codex task = nothing starts."""
    import subprocess, codex_launch
    if not codex_launch.set_up(): return []      # #5318, #5324: a Linux machine without the Codex settings file starts nothing
    runs = HERE / ".runs" / "codex"
    lock = runs / "auto.lock"
    if not list(runs.glob("approved-*.json")): return []
    if __import__("placement").why_not("codex", HERE / ".runs"): return []      # #5323
    if lock.exists() and time.time() - lock.stat().st_mtime < LOCK_S: return []
    lock.write_text(str(time.time()), encoding="utf-8")
    subprocess.Popen([sys.executable, str(HERE / "codex_auto.py"), "pass"], cwd=str(HERE.parent.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=__import__("runner").no_window())
    return ["started"]

def hand_over(env, n, R):
    """-> True once the PR of n is Claude's (provider_run.to_claude). Under Codex's one-run lock; while another run holds it (#6372: often why no fix
    could start) only a task that no live run claims."""
    import codex_task as T, provider_run
    def go(): return T.handoff_failed_fix(env, n, lambda n, **kw: provider_run.to_claude(R, n, **kw))
    try:
        with T.L.one_at_a_time(env.system): return go()
    except T.B.Busy:
        return n not in T.active_hands(env.runs, R.pid_alive) and go()

def one_pass():
    import codex_task as T, provider_run, runner as R
    env = T.Env()
    try:
        def run_fix(n, model, effort):
            if why := provider_run.refused_now("codex", R): env.say(f"Codex #{n}: no fix round: {why}"); return 1      # #6182: the same gate as a new task; the refused-fix wait follows
            return T.main(["fix", str(n), "--model", model, "--effort", effort], env=env)
        def ci_waits(n, info, reason):
            from auto_wait import MAIN_RED_STATE
            held = (R.RUNS / str(n) / MAIN_RED_STATE).is_file()
            if not held and reason != "failed check": return False
            try:
                R.main_red_gate(n, info["pr"], recover=True)
            except R.MainRedWaiting:
                return True
            return held  # recovery may change the head or CI; decide from fresh info next pass
        def comment(n, text): R.gh("issue", "comment", str(n), "--body", text)
        def handoff(n): return hand_over(env, n, R)
        def park(n): R.gh("issue", "edit", str(n), "--add-label", "blocked", "--add-label", "needs-orchestrator", "--remove-label", "in-progress")      # #4183: as conflicts.py parks a Claude issue
        import tester
        def level_of(info):      # #4181: the one level rule (reviewer's TEST line, sync/speech code, no game file = T0), from the PR's changed files
            rc, out = R.gh("pr", "view", str(info.get("pr")), "--json", "files")
            try: files = json.loads(out).get("files") or [] if rc == 0 else None
            except ValueError: files = None
            return tester.effective_level(info.get("review"), "" if files is None else "".join(f"diff --git a/{f.get('path')} b/{f.get('path')}\n" for f in files))
        def run_test(n, pr, level, head):
            try: ok, why = R.start_cloud_tester(n, pr, level, head)
            except R.TesterHeld as e: R.tester_told(n, pr, str(e)); return HELD
            if ok: return 0
            return 1 if why.startswith("tester start failed") else HELD
        for n, what in tick(env, run_fix, R.FIX_ROUNDS, R.resume_lookup, lambda i: R.resume_of(i)[0], comment, run_test, level_of, park,
                            handoff=handoff, alive=R.pid_alive, ci_going=lambda n, pr: env.ci_going(n, pr), ci_waits=ci_waits): env.say(f"Codex #{n}: {what}")
    finally: (Path(env.runs) / "auto.lock").unlink(missing_ok=True)

if __name__ == "__main__" and sys.argv[1:] == ["pass"]: one_pass()
