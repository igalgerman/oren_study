"""#6180 The Claude adapter's one model call: the only file that builds a `claude -p` command line (remote.send, a message to a running cloud session, is the other `-p`).
A step never calls this file: it asks model_call.ask. runner.claude_hidden (a whole local task run) takes its command line from argv()."""
import json, os, shutil, subprocess
import model_pins, testguard

RUN = None      # tests put a fake claude here; None = subprocess.run
NW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
WHOLE = (None, "end_turn", "stop_sequence")      # stop_reason of an answer that ended by itself; max_tokens, tool_use, refusal ... = not a whole answer

def argv(model, effort="", flags=(), keep=False):
    """keep = the session stays on disk. `flags` go last: --allowedTools takes a list and would swallow what follows; the prompt goes on stdin."""
    return model_pins.pin([shutil.which("claude") or "claude", "-p", "--model", model, *(["--effort", effort] if effort else []), *([] if keep else ["--no-session-persistence"]),
                           "--output-format", "json", *flags])

def _json(out):
    """What it printed as JSON: the whole output, or its last line when something else was printed before it. {} = none."""
    for s in (out or "", ((out or "").strip().splitlines() or [""])[-1]):
        try: d = json.loads(s)
        except ValueError: continue
        return d if isinstance(d, dict) else {}
    return {}

def read(out):
    """pure: what claude printed -> (the answer, '') | ('', why it is no whole answer)."""
    d = _json(out)
    if d.get("type") != "result": return "", "no readable answer"
    if d.get("subtype") != "success" or d.get("is_error"): return "", f"claude stopped: {d.get('subtype') if d.get('subtype') != 'success' else 'error'}"
    if d.get("stop_reason") not in WHOLE: return "", f"the answer was cut off: {d['stop_reason']}"
    text = d.get("result")
    return (text.strip(), "") if isinstance(text, str) and text.strip() else ("", "empty answer")

def span(s): return f"{s // 60:g} min" if s >= 120 else f"{s:g} s"

def ask(prompt, *, entity, model, effort, timeout, flags=(), cwd=None, plan_only=False, **_):
    """The harness item `ask` (harness.py). plan_only = the API key variables are taken out of its environment: plan usage only."""
    import usage_entities as UE
    go = RUN or subprocess.run
    if testguard.real_claude(go): return "task", "BLOCKED (#5974): a test started a real claude", 0, ""
    UE.log_start(entity, model)      # #1482
    env = {k: v for k, v in os.environ.items() if not (plan_only and k in KEYS)}
    try: p = go(argv(model, effort, flags), input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, cwd=str(cwd) if cwd else None, env=env, creationflags=NW)
    except subprocess.TimeoutExpired: return "timeout", f"timeout after {span(timeout)}", 0, ""
    except OSError as e: return "error", f"could not start claude: {type(e).__name__}", 0, ""
    d, tokens = _json(p.stdout), 0
    if d.get("usage"): tokens = UE.usage_tokens(d["usage"]); UE.record_headless(entity, model, d["usage"], d.get("total_cost_usd"))      # a call that failed was paid too
    text, why = read(p.stdout)
    if p.returncode or why:
        said = (p.stderr or "").strip() or str(d.get("result") or d.get("error") or "" if d else p.stdout or "")
        return "error", f"claude exit {p.returncode}" if p.returncode else why, tokens, said
    return "ok", text, tokens, ""
