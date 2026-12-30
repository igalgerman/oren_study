#!/usr/bin/env python3
"""#6180 The Codex adapter's one model call: a prompt in, a whole answer out; no task, no branch, no pull request. docs/agents/codex.md, "One model call".
Only model_call.ask comes here, through the registry (harness.py `ask`). ask() starts this file as a process of its own: a Codex run holds the one-run lock and changes the file mask of its process.
Codex gets the text on stdin, in an empty folder or (needs "repo") in a plain copy of the tracked files: no .git, no token. The checks, plan lines, sandbox and hard stops are those of a
task (codex_task.py). Nothing in its folder comes back: only its last message counts, and only when it ends with the line RESULT: DONE (a cut-off answer has none).
The child prints the answer as one JSON line and then `RESULT: DONE`, or only `RESULT: LIMIT <reason>` / `RESULT: FAILED <reason>`."""
import argparse, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import codex_launch as L, codex_task as T, run_facts
import provider_run as PR, usage_entities as UE

RUN = None                     # tests run the child here; None = subprocess.run
END = "RESULT: DONE"
MIN_S, SLACK_S = 120, 60       # its checks alone take many seconds: a shorter call is never started; the child gets SLACK_S more to end the run and clean up
NEEDS = ("text", "repo")

def ask(prompt, *, model, effort, needs, timeout, cwd, c, step, entity, **_):
    """The harness item `ask` (harness.py) -> (kind, text, tokens, detail). What Codex cannot do is kind "task": nothing is started and Codex is not blocked for it."""
    if needs not in NEEDS: return "task", "Codex cannot run the factory's commands", 0, ""
    if timeout < MIN_S: return "task", f"the time limit is too short for Codex (under {MIN_S} s)", 0, ""
    name = (c["providers"]["codex"].get("ids") or {}).get(model, model)
    argv = [sys.executable, str(HERE / "codex_call.py"), "--step", step, "--entity", entity, "--model", name, "--effort", effort, "--needs", needs, "--seconds", str(int(timeout)), *(["--folder", str(cwd)] if cwd else [])]
    try: p = (RUN or subprocess.run)(argv, input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout + SLACK_S,
                                     env={**os.environ, "PYTHONUTF8": "1"}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired: return "timeout", "the run did not end in time", 0, ""
    kind, why = PR.kind_of(p.returncode, p.stdout)
    if kind != "ok": return kind, why, 0, ""
    try: d = json.loads(p.stdout.strip().splitlines()[-2]); return "ok", str(d["text"]), int(d["tokens"]), ""
    except (ValueError, LookupError, TypeError): return "task", "no readable answer", 0, ""

def wrap(prompt, needs):
    where = "The files in this folder are a plain copy of the repository (no git; AGENTS.md holds its rules): read what you need, change nothing. " if needs == "repo" else "There are no files here. "
    return ("The factory asks you one question. " + where + "You have no GitHub access and no network. Your last message is the whole answer, in exactly the form the text below asks for. "
            f"After it add one last line, alone: `{END}`. Leave that line out if you could not give the whole answer.\n\n--- the text ---\n{prompt}\n")

def whole(res):
    """pure: what codex_task.parse read -> (the answer, '') | ('', why it is no whole answer). The reason never holds Codex's own words."""
    *body, last = res["final"].rstrip().splitlines() or [""]
    if res["status"] == "ok" and last.strip() == END: return ("\n".join(body).strip(), "") if "".join(body).strip() else ("", "empty answer")
    return "", "no whole answer" if res["why"] in res["final"] else res["why"]

def run(env, cfg, prompt, a, t0):
    before, lim = T.may_start(env, cfg, 0, "run", a.model)
    task = Path(cfg["work"]) / "ws" / f"call-{time.strftime('%m%d-%H%M%S')}"
    task.mkdir(parents=True)
    try:
        if a.needs == "repo":
            src = Path(a.folder or env.main)
            T.hand_in(src, task, [f for f in T._sh(env.sh, ["git", "ls-files", "-z"], src).split("\0") if f.strip()])
        argv = T.exec_argv(cfg, task, a.model, a.effort)
        left = max(1, a.seconds - (time.time() - t0))
        try: (rc, out, err, late), stopped = T.watch(env, cfg, 0, lambda: L.launch(cfg, env.system, *L.codex_cmd(cfg, argv), cwd=task, stdin=wrap(prompt, a.needs), timeout=left), lim)
        finally: L.settle(cfg, env.system, task)
    finally: shutil.rmtree(task, ignore_errors=True)
    res = T.parse(out, err, rc, late)
    use = run_facts.codex_lines(T.worker_lines(cfg, env.system, f"*{res['thread']}.jsonl") if res["thread"] else [])
    used = {k: use[k] for k in run_facts.TOK if use[k] is not None}
    env.stat(0, "codex_call", harness="codex", model=a.model, effort=a.effort, step=a.entity, plan_week_before=before, plan_week_after=use["week_pct"], **used)
    if stopped: res = {**res, "status": stopped[0], "why": stopped[1]}
    T.note_limit(env, res)      # #6755
    text, why = ("", res["why"]) if stopped else whole(res)
    if not text: env.say(("RESULT: LIMIT" if res["status"] == "limit" else "RESULT: FAILED") + f" {why}"); return 1
    if any(v in text for v in T.known_secrets(env, cfg)): raise L.Refused("a secret value is in the answer: not used")      # a step may write its answer to GitHub
    tokens = UE.usage_tokens({"input_tokens": used.get("input"), "output_tokens": used.get("output"), "cache_read_input_tokens": used.get("cache_read")})
    env.say(json.dumps({"text": text, "tokens": int(tokens)})); env.say(END)
    return 0

def main(argv=None, env=None, settings=None, prompt=None):
    t0 = time.time()
    ap = argparse.ArgumentParser(prog="codex_call.py", description=__doc__.splitlines()[0], allow_abbrev=False)
    for k in ("step", "entity", "model"): ap.add_argument(f"--{k}", required=True)
    ap.add_argument("--effort", required=True, choices=T.EFFORTS); ap.add_argument("--needs", required=True, choices=NEEDS); ap.add_argument("--seconds", type=int, required=True); ap.add_argument("--folder")
    a = ap.parse_args(argv)
    env = env or T.Env()
    prompt = sys.stdin.read() if prompt is None else prompt
    try:
        import model_call, placement, providers
        if model_call.row(providers.cfg(), a.step)[0] != "codex": raise L.Refused(f"the owner's row does not give {a.step} to Codex")      # Codex runs only on the owner's word (docs/agents/codex.md)
        if not re.fullmatch(r"[A-Za-z0-9._-]+", a.model): raise L.Refused("the model name has unexpected characters")
        cfg = L.load_settings(settings, env.system.linux)
        with L.one_at_a_time(env.system):
            if why := placement.why_not("codex", HERE / ".runs"): raise L.Refused(why)
            return run(env, cfg, prompt, a, t0)
    except (L.Refused, OSError, ValueError) as e:
        env.say(f"RESULT: FAILED {e}"); return 1

if __name__ == "__main__": sys.exit(main())
