"""#5061 The runner's side of the provider router (providers.py): start a routed task, go past a provider that is blocked, never a dead stop.
worker(...)   the pick of a fresh task; a Codex pick runs here (codex_task.py run --standing), a Claude pick goes back to the runner's own start.
pass_pick(...)  while Claude may start nothing (week used, governor stop, cloud paused) one ready task may still start on another provider.
Off ([role_routing] worker = "claude") nothing here runs."""
import re, subprocess, sys, time
from pathlib import Path
import no_lane as NL, providers as P

HERE = Path(__file__).resolve().parent
CODEX_S = 80 * 60      # codex_task's own run limit (60 min) + its checks, push and PR
MSG = (("limit", re.compile(r"RESULT: LIMIT|no new task from|a task stops at", re.I)), ("busy", re.compile(r"another Codex run is going|the PC is busy", re.I)),
       ("login", re.compile(r"codex login|not logged in|credential|sign in again", re.I)), ("timeout", re.compile(r"timed out|ran too long|time limit", re.I)),
       ("outage", re.compile(r"\b50[0-4]\b|overloaded|stream disconnected|connection|usage reading|unknown \(no", re.I)),
       ("error", re.compile(r"user check fails|settings", re.I)))

def kind_of(rc, out):
    """pure: the end of a Codex run -> ('ok', its PR) | (block kind, why) | ('task', why) = this task only: the provider itself is fine."""
    last = next((l.strip() for l in reversed((out or "").splitlines()) if re.match(r"\s*(RESULT:|QUESTION:)", l)), "")
    if rc == 0 and last.startswith("RESULT: DONE"): return "ok", last[len("RESULT: DONE"):].strip()
    if rc is None: return "timeout", "the run did not end in time"
    if not last: return "error", f"no RESULT line (exit {rc})"
    if last.startswith("RESULT:"):
        for kind, rx in MSG:
            if rx.search(last): return kind, last
    return "task", last

def codex(n, e, c, timeout=CODEX_S):
    model = (c["providers"]["codex"].get("ids") or {}).get(e["model"], e["model"])
    try: p = subprocess.run([sys.executable, str(HERE / "codex_task.py"), "run", str(n), "--model", model, "--effort", e["effort"], "--standing"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                            stdin=subprocess.DEVNULL, timeout=timeout, env={**__import__("os").environ, "PYTHONUTF8": "1"}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired: return None, ""
    return p.returncode, (p.stdout or "") + (p.stderr or "")

RUN = {"codex": codex}      # Claude is not here: the runner starts it itself

def fresh_labels(labels, model, effort):
    """pure: the task's labels with the runner's own step up (a retry, rule 31, budget shift) in place of its first model and effort."""
    return [l for l in labels if not l.startswith(("model:", "effort:", "tier:"))] + [f"model:{model}", f"effort:{effort}"]

def worker(n, labels, c, alarm=None, log=None, unlabel=None, runs=None, now=time.time, run=None, usage=None, after=None):
    """-> {'claude': entry} the runner starts it | {'done': text} another provider opened the PR | {'wait': text}. Every try is one provider: a failed one is
    noted as blocked (or skipped for this task only) and the next pick goes past it, so this always ends."""
    run, log, skip = run or RUN, log or (lambda t: None), set()
    while True:
        e = P.choose(n, "worker", labels, c, runs, now(), usage, alarm, after=after, skip=skip)
        if e is None: return {"wait": "WAITING: no provider can take this task now; it starts by itself when one is free (#5061)"}
        log(f"provider pick: {P.label(e)}, {e['mode']} (needs {e['need']:g}, has {e['grade']:g}" + (", one step weaker)" if e["weaker"] else ")"))
        if e["provider"] not in run:
            P.note_record(n, "worker", e, runs, now())
            return {"claude": e}
        kind, why = kind_of(*run[e["provider"]](n, e, c))
        if kind == "ok":
            P.clear_block(e["provider"], e["mode"], runs); P.note_record(n, "worker", e, runs, now())
            return {"done": why}
        log(f"{P.label(e)} did not finish ({kind}): {why[:200]}")
        if kind != "task": P.note_block(e["provider"], e["mode"], kind, why, runs, now())
        if unlabel: unlabel(n)      # codex_task marks the task `hand` (#5068; `manual` before); the next provider takes it over
        skip.add(e["provider"]); after = e if kind not in ("busy", "task") else None

def claude_stop(gv, paused=""):
    """pure: why Claude may start nothing now ('' = it may)."""
    w = gv.get("week_pct")
    if gv.get("limit_hit") or (w is not None and w >= 99): return "week used up"
    if paused: return paused
    return "governor stop" if gv.get("stop") or gv.get("budget_zero") or gv.get("lanes") == 0 else ""

def pass_pick(issues, pairs, gv, paused, c, choose_one, runs=None, now=None, usage=None):
    """After a pass picked for Claude: keeps Claude's block in step with the governor, and when Claude may start nothing gives ONE ready task to another provider.
    choose_one(gv) = the pass choice with Claude's stops taken out -> pairs. -> the pairs to start."""
    if not P.routed(c, "worker"): return pairs
    now = time.time() if now is None else now
    why, mine = claude_stop(gv, paused), (P.state(runs).get("blocks") or {}).get("claude/online") or {}
    if not why:
        if mine.get("kind") == "governor": P.clear_block("claude", "online", runs)
        return pairs
    P.note_block("claude", "online", "governor", why, runs, now, until=now + 2 * 3600)      # taken off above by the first pass that may start Claude again
    if pairs: return pairs
    usage = usage or P.usage_now(runs, now)
    free = {**gv, "stop": False, "week_pct": 0, "limit_hit": False, "pace_far": False, "budget_zero": None, "provider": True,      # provider: runner.pass_now takes `lanes` as it is: one lane past the busy ones
            "lanes": sum("in-progress" in i["labels"] for i in issues) + 1}
    for i, _ in choose_one(free)[:1]:
        if P.pick(c, "worker", i["labels"], P.state(runs), usage, now): return [(i, "remote")]
    return pairs

# ---------------------------------------------------------------- the runner's hooks (R = the runner module); an error here = the old way, never a lost task
def _claude(model, effort): return {"provider": "claude", "mode": "online", "model": model, "effort": effort}

def _err(R, n, what, e): R.log_line(f"{R.now()} #{n}: provider {what} failed, the old rules go on: {e!r} (#5061)")

def stays(R, n, labels):
    """A task that only Claude goes on with: the review lane, an owner-only model, the fast path, a waiting owner answer, an open PR."""
    return bool(R.lane_of(labels) == "review" or "model:fable" in labels or R.fast_ok(labels) or R.pending_answer(n) or R.find_pr(n))

def hook(R, issue, model, effort, stepped, log, refused=""):
    """process_locked: before a fresh worker starts (and when the cloud refused it). -> {} the runner goes on as before | {model, effort} Claude with this rung |
    {text} the end of this run (another provider opened the PR, or nothing can take it and it waits)."""
    n, labels = issue["number"], issue["labels"]
    try:
        if not refused: P.note_record(n, "worker", _claude(model, effort), R.RUNS)
        if not P.routed(R.CFG, "worker") or stays(R, n, labels): return {}
        old = _claude(model, effort) if refused else None
        if refused: P.note_block("claude", "online", "outage", refused, R.RUNS)
        got = worker(n, fresh_labels(labels, model, effort) if stepped or refused else labels, R.CFG, alarm=R.tell_orchestrator, log=lambda t: R.log_to(log, f"[runner] #{n}: {t}"),
                     unlabel=lambda k: R.set_labels(k, remove=sorted(NL.NO_LANE)), runs=R.RUNS, after=old)
        if "claude" in got: return {"model": got["claude"]["model"], "effort": got["claude"]["effort"]}
        if not refused or "done" in got: R.set_labels(n, remove=["in-progress"])      # refused and nobody took it: the runner goes on with this task, so the label stays
        return {"text": got.get("wait") or f"WAITING: Codex opened {got['done']}; its review, fixes and merge go on by themselves (codex_auto.py)"}
    except Exception as e: _err(R, n, "routing", e); return {}

def refused(R, issue, model, effort, log, error):
    """The cloud refused Claude's start: the refusal is recorded as before -> the end text when another provider did the task, '' = the runner goes on as before."""
    R.record_refusal(issue["number"], error)
    text = hook(R, issue, model, effort, True, log, refused=error).get("text", "")
    return text if "opened" in text else ""

def limit_hit(R):
    if P.routed(R.CFG, "worker"): P.note_block("claude", "online", "limit", "the usage limit ended a worker", R.RUNS)

def after_pass(R, issues, pairs, gv, paused, refuse):
    try:
        if (R.CFG.get("providers") or {}).get("codex", {}).get("enabled") and not __import__("os").environ.get("OREN_TEST"): P.usage_now(R.RUNS)      # the panel's Codex row, also with the router off
        by = {i["number"]: i["labels"] for i in issues}
        no = lambda n: bool(refuse and refuse(n)) or stays(R, n, by.get(n, []))      # a task only Claude goes on with is no pick while Claude is stopped: hook() would start Claude past its stop
        return pass_pick(issues, pairs, gv, paused, R.CFG, lambda g: R.pass_now(issues, g, no), R.RUNS)
    except Exception as e: _err(R, 0, "pass pick", e); return pairs

def _pick(R, n, role, model, effort, labels, avoid=""):
    if not P.routed(R.CFG, role): return model, effort
    e = P.choose(n, role, labels, R.CFG, R.RUNS, avoid=avoid, alarm=R.tell_orchestrator)
    return (e["model"], e["effort"]) if e and e["provider"] == "claude" else (model, effort)      # only Claude can review or test today (config `roles`)

def review(R, n, plan):
    """The review plan with the router's model and effort when the reviewer role is switched to it (a provider other than the implementer's first)."""
    try:
        made = (P.record(n, R.RUNS).get("implementer") or {}).get("provider", "")
        m, e = _pick(R, n, "reviewer", plan["model"], plan["effort"], ["tier:strong", f"effort:{plan['effort']}"], made)
        return {**plan, "model": m, "effort": e}
    except Exception as x: _err(R, n, "reviewer", x); return plan

def tester(R, n, model):
    """The tester's model, and the task's record of it."""
    try:
        m, e = _pick(R, n, "tester", model, "medium", ["tier:standard"]); P.note_record(n, "tester", _claude(m, e), R.RUNS); return m
    except Exception as x: _err(R, n, "tester", x); return model

def note_review(R, n, plan):
    """The reviewer in the task's record: what the review really ran with."""
    try:
        if n and (plan or {}).get("model"): P.note_record(n, "reviewer", _claude(plan["model"], plan.get("effort")), R.RUNS)
    except Exception as x: _err(R, n, "reviewer record", x)
