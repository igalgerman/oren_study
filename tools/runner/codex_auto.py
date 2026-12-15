#!/usr/bin/env python3
"""#4156 A Codex PR is fixed by itself, as a Claude PR is: a review FIX, a failed check, a failed tester run or a conflict starts `codex_task fix`
(same model and effort as the approved run), within the plan limits of #4152 (codex_task refuses at 80%), at most FIX_ROUNDS rounds (the runner's number).
Only an approved task (the owner's words of its first `run`) is ever touched; nothing here starts a new task. docs/agents/codex.md.
  tick(env, run_fix)  one pass over the approved tasks; run_fix(n, model, effort) -> exit code of codex_task fix. Pure decisions in why_fix / next_step."""
import json, sys, time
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

def tick(env, run_fix, limit, info_of, step_of, comment):
    """One pass. info_of(n) -> the open PR's resume info or None; step_of(info) -> its resume step; comment(n, text) posts the fixed words.
    -> [(n, what)] of what happened, for the log."""
    import codex_task as T
    out = []
    for f in sorted(Path(env.runs).glob("approved-*.json")):
        try: n = int(f.stem.split("-", 1)[1])
        except ValueError: continue
        a = T.approval(env, n)
        info = info_of(n)
        if not info or not a.get("model") or not a.get("effort"): continue      # no open ready PR, or approved before the model was recorded: by hand
        act = next_step(why_fix(step_of(info), info.get("ci_red")), T.rounds(env, n), limit)
        if act == "fix":
            out.append((n, f"fix round {T.rounds(env, n) + 1}/{limit}: {run_fix(n, a['model'], a['effort'])}"))
        elif act == "stop" and not stopped_file(env, n).exists():
            stopped_file(env, n).write_text(json.dumps({"issue": n, "at": time.time()}), encoding="utf-8")
            comment(n, f"Runner: the Codex PR is still red after {limit} fix rounds; the orchestrator takes it from here.")
            out.append((n, "stop"))
    return out

LOCK_S = 70 * 60      # a fix run lasts at most 60 min (codex_task --minutes): one pass at a time

def run_tick():
    """The watchdog's step: starts ONE detached pass (a fix run is long; the step must not block the loop). No approved Codex task = nothing starts."""
    import subprocess
    runs = HERE / ".runs" / "codex"
    lock = runs / "auto.lock"
    if not list(runs.glob("approved-*.json")): return []
    if lock.exists() and time.time() - lock.stat().st_mtime < LOCK_S: return []
    lock.write_text(str(time.time()), encoding="utf-8")
    subprocess.Popen([sys.executable, str(HERE / "codex_auto.py"), "pass"], cwd=str(HERE.parent.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=__import__("runner").no_window())
    return ["started"]

def one_pass():
    import codex_task as T, runner as R
    env = T.Env()
    try:
        def run_fix(n, model, effort): return T.main(["fix", str(n), "--model", model, "--effort", effort], env=env)
        def comment(n, text): R.gh("issue", "comment", str(n), "--body", text)
        for n, what in tick(env, run_fix, R.FIX_ROUNDS, R.resume_lookup, lambda i: R.resume_of(i)[0], comment): env.say(f"Codex #{n}: {what}")
    finally: (Path(env.runs) / "auto.lock").unlink(missing_ok=True)

if __name__ == "__main__" and sys.argv[1:] == ["pass"]: one_pass()
