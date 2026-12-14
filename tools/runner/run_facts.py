"""#4086 what every task's run shows: harness (claude | codex), model, effort and usage, per run and summed per task. Pure readers, no network, no model.
A value that is not known is the word `unknown` (usage: None in the readers), never a guess and never 0.
  harness_of(model)       the model name -> claude | codex | unknown
  task_runs / task_total  stats.jsonl events of one task -> its runs (role, harness, model, effort, input, output, cache_read) and their sum
  missing_facts(events)   run lines without role / harness / model / effort / numeric tokens (the usage test fails on any)
  fmt_run / usage_text    one plain line of a run (journal task view, console diary)
  codex_run / codex_runs  Codex usage: the LAST token_count of a rollout file under ~/.codex/sessions (its `rate_limits` = the 5 h and week windows, `info.total_token_usage` =
                          tokens); model + effort from its `turn_context`. Only numbers and these two words are read, never a message. Nothing here starts Codex."""
import json
from pathlib import Path

UNKNOWN = "unknown"
TOK = ("input", "output", "cache_read")
CODEX_MODELS = ("gpt", "codex", "o1", "o3", "o4")
CLAUDE_MODELS = ("claude", "sonnet", "opus", "haiku", "fable")
CODEX_ROOT = Path.home() / ".codex" / "sessions"

def harness_of(model):
    m = str(model or "").strip().lower()
    if not m or m == UNKNOWN: return UNKNOWN
    if any(k in m for k in CLAUDE_MODELS): return "claude"
    return "codex" if m.startswith(CODEX_MODELS) else UNKNOWN

def known(v): return UNKNOWN if v is None or str(v).strip() in ("", "None") else str(v)
def _int(v): return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None

# ---------------------------------------------------------------- the runs of a task (the runner's stats.jsonl lines)
def _usage(e):
    """a run line's tokens: the three numbers, or None when the session reported nothing (the line then carries zeros, #2051)."""
    t = [_int(e.get(k)) for k in TOK]
    return None if None in t or not sum(t) else t

def task_runs(events, n):
    """pure: stats events of issue n -> its run lines in order, one dict each: role, harness, model, effort, input, output, cache_read (None = unknown)."""
    out = []
    for e in events:
        if not isinstance(e, dict) or e.get("issue") != n or not e.get("role"): continue
        t = _usage(e) or [None] * 3
        out.append({"role": e["role"], "event": e.get("event"), "harness": known(e.get("harness")) if e.get("harness") else harness_of(e.get("model")),
                    "model": known(e.get("model")), "effort": known(e.get("effort")), **dict(zip(TOK, t))})
    return out

def task_total(runs):
    """pure: runs -> {runs, unknown_runs, input, output, cache_read} summed over the runs that reported; None when none did."""
    got = [r for r in runs if r["input"] is not None]
    return {"runs": len(runs), "unknown_runs": len(runs) - len(got), **{k: (sum(r[k] for r in got) if got else None) for k in TOK}}

def missing_facts(events):
    """pure: run lines (events with a role) that lack role, harness, model, effort or a numeric input/output/cache_read -> those lines."""
    import usage_monitor as M
    return [e for e in events if isinstance(e, dict) and e.get("event") in M.RUN_ROLE
            and not (e.get("role") and e.get("harness") and e.get("model") and e.get("effort") and all(isinstance(e.get(k), int) for k in TOK))]

def stat_fields(event, extra, who=None):
    """pure: the harness / model / effort a stats line carries. A start names its own; a run line (worker_done, fix_done, review_*, test_*) takes its own model and effort, else a worker or fix
    run takes those of the start the runner saw (`who`); anything not known is `unknown`, never the last other run's."""
    import usage_monitor as M
    role = M.RUN_ROLE.get(event)
    if event != "start" and not role: return {}
    mine = who if role in (None, "worker", "fix") else None
    model = known(extra.get("model") or (mine or {}).get("model")); effort = known(extra.get("effort") or (mine or {}).get("effort"))
    return {"harness": known(extra.get("harness")) if extra.get("harness") else harness_of(model), **({} if event == "start" else {"model": model, "effort": effort})}

def usage_text(r):
    return UNKNOWN if r.get("input") is None else f"input={r['input']} output={r['output']} cache_read={r['cache_read']}"

def fmt_run(r):
    return f"harness={known(r.get('harness'))} model={known(r.get('model'))} effort={known(r.get('effort'))} usage={usage_text(r)}"

# ---------------------------------------------------------------- Codex (read only; the rollout files are written by Codex itself)
def _pct(win): return win.get("used_percent") if isinstance(win, dict) and isinstance(win.get("used_percent"), (int, float)) else None

def codex_run(path):
    """pure-ish: one rollout file -> {file, harness: codex, model, effort, input (fresh = input - cached), output, cache_read, five_h_pct, week_pct}; what the file lacks is unknown / None."""
    model = effort = at = None; usage = None; five = week = None
    try: lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError: lines = []
    for l in lines:
        try: d = json.loads(l)
        except ValueError: continue
        p = d.get("payload") if isinstance(d, dict) else None
        if not isinstance(p, dict): continue
        if d.get("type") == "turn_context":
            model = p.get("model") or model; effort = p.get("effort") or p.get("reasoning_effort") or effort
        if p.get("type") == "token_count":
            u = ((p.get("info") or {}).get("total_token_usage")) if isinstance(p.get("info"), dict) else None
            if isinstance(u, dict) and _int(u.get("input_tokens")) is not None and _int(u.get("output_tokens")) is not None:
                cached = _int(u.get("cached_input_tokens")) or 0
                usage = (max(0, u["input_tokens"] - cached), u["output_tokens"], cached)
            rl = p.get("rate_limits") if isinstance(p.get("rate_limits"), dict) else {}
            five, week = _pct(rl.get("primary")), _pct(rl.get("secondary"))
            at = d.get("timestamp") or at
    return {"file": Path(path).name, "harness": "codex", "model": known(model), "effort": known(effort), "at": at, "five_h_pct": five, "week_pct": week,
            **dict(zip(TOK, usage or (None, None, None)))}

def codex_runs(root=None, since=0):
    """every rollout-*.jsonl under the sessions root (default ~/.codex/sessions) changed after `since` -> [codex_run]. No folder = []."""
    root = Path(root) if root else CODEX_ROOT
    try: files = sorted(f for f in root.rglob("rollout-*.jsonl") if f.stat().st_mtime >= since)
    except OSError: return []
    return [codex_run(f) for f in files]
