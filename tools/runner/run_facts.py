"""#4086 what every task's run shows: harness (claude | codex), model, effort, usage and the plan percent before / after, per run and summed per task. Pure readers, no network, no model.
A value that is not known is the word `unknown` (a reader returns None), never a guess and never 0.
  harness_of(model)        the model name -> claude | codex | unknown
  stat_fields / plan_*     what a stats.jsonl line carries: harness, model, effort (a review or test run its OWN model, never the worker's); on a run line the plan percent (5 h, week)
                           at its end and at the end of the task's run before (or its start): from governor.json, `unknown` when missing or older than 15 min
  usage_triple / usage_fields / task_total   the ONE place that decides if a run reported usage (all three numbers, not all zero: a stats line carries 0 when the session reported none, #2051)
                           and sums the runs of a task (journal task view, console line)
  missing_facts(events)    run lines without role / harness / model / effort / numeric tokens (the usage test fails on any)
  codex_run / codex_lines  Codex usage: the LAST token_count of a rollout file under ~/.codex/sessions (its `rate_limits` = the plan windows, told apart by length, `info.total_token_usage` = tokens);
                           model + effort from its `turn_context`. Only numbers and these words are read, never a message. `run_tokens.py --codex <rollout>` prints it as the TOKENS line a worker
                           puts in its comment, so the existing path (note_tokens -> stat) records it. Nothing here starts Codex."""
import json
from pathlib import Path

UNKNOWN = "unknown"
TOK = ("input", "output", "cache_read")
CODEX_MODELS = ("gpt", "codex", "o1", "o3", "o4")
CLAUDE_MODELS = ("claude", "sonnet", "opus", "haiku", "fable")

def harness_of(model):
    m = str(model or "").strip().lower()
    if not m or m == UNKNOWN: return UNKNOWN
    if any(k in m for k in CLAUDE_MODELS): return "claude"
    return "codex" if m.startswith(CODEX_MODELS) else UNKNOWN

def known(v): return UNKNOWN if v is None or str(v).strip() in ("", "None") else str(v)
def _int(v): return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None

MODEL_MAX = 24            # the longest model name kept (journal and console line alike)
GOV_STALE_S = 900         # a governor reading older than this is unknown (journal_events.py uses this one)
OWN_MODEL = {"reviewer": "review_model", "tester": "tester_model"}      # a review / test run line names its own model here; its `model` key is the worker's (#713)

# ---------------------------------------------------------------- usage of a run and of a task
def usage_triple(d):
    """pure: a run's dict (a stats line or a journal detail) -> (input, output, cache_read), or None when it did not report (a number missing, a word `unknown`, or all zero)."""
    t = [_int((d or {}).get(k)) for k in TOK]
    return None if None in t or not sum(t) else tuple(t)

def usage_fields(d):
    """pure: -> {input, output, cache_read} with the word `unknown` for each when the run did not report."""
    return dict(zip(TOK, usage_triple(d) or (UNKNOWN,) * 3))

def task_total(rows):
    """pure: run dicts -> {runs, unknown_runs, input, output, cache_read}: the sum over the runs that reported, `unknown` for each when none did."""
    got = [t for t in map(usage_triple, rows) if t]
    return {"runs": len(rows), "unknown_runs": len(rows) - len(got), **dict(zip(TOK, map(sum, zip(*got)) if got else (UNKNOWN,) * 3))}

def missing_facts(events):
    """pure: run lines (events with a role) that lack role, harness, model, effort or a numeric input/output/cache_read -> those lines."""
    import usage_monitor as M
    return [e for e in events if isinstance(e, dict) and e.get("event") in M.RUN_ROLE
            and not (e.get("role") and e.get("harness") and e.get("model") and e.get("effort") and all(isinstance(e.get(k), int) for k in TOK))]

# ---------------------------------------------------------------- what a stats line carries
def stat_fields(event, extra, who=None):
    """pure: the harness / model / effort of a stats line. A start names its own harness. A run line takes the model of ITS run: a reviewer `review_model`, a tester `tester_model` (effort unknown,
    the line has none); a worker or fix run its own `model` / `effort`, else those of the start the runner saw (`who`). Anything not known is `unknown`, never another run's."""
    import usage_monitor as M
    role = M.RUN_ROLE.get(event)
    if event != "start" and not role: return {}
    if role in OWN_MODEL: model, effort = known(extra.get(OWN_MODEL[role])), UNKNOWN
    else:
        model = known(extra.get("model") or (who or {}).get("model")); effort = known(extra.get("effort") or (who or {}).get("effort"))
    return {"harness": known(extra.get("harness")) if extra.get("harness") else harness_of(model), **({} if event == "start" else {"model": model, "effort": effort})}

def plan_now(runs, now):
    """-> {week, five_h}: the plan percent the governor last saw (governor.json `week_pct` / `pct`); None for one that is missing or when the reading is older than GOV_STALE_S."""
    out = {"week": None, "five_h": None}
    try:
        p = Path(runs) / "governor.json"; g = json.loads(p.read_text(encoding="utf-8"))
        at = g.get("now") if isinstance(g.get("now"), (int, float)) and not isinstance(g.get("now"), bool) else p.stat().st_mtime
        if now - at <= GOV_STALE_S: out = {"week": g.get("week_pct"), "five_h": g.get("pct")}
    except (OSError, ValueError, AttributeError): pass
    return {k: (v if isinstance(v, (int, float)) and not isinstance(v, bool) else None) for k, v in out.items()}

def plan_fields(before, after):
    """pure: two plan_now readings -> the four numbers of a run line: plan_week_before/after, plan_5h_before/after (None = unknown; `before` None = no earlier reading of this task)."""
    b = before or {}
    return {"plan_week_before": b.get("week"), "plan_week_after": after.get("week"), "plan_5h_before": b.get("five_h"), "plan_5h_after": after.get("five_h")}

# ---------------------------------------------------------------- Codex (read only; the rollout files are written by Codex itself)
WEEK_MIN, FIVE_H_MAX_MIN = 7 * 24 * 60, 6 * 60

def codex_windows(rate_limits):
    """pure: a rate_limits dict -> {five_h_pct, five_h_reset, week_pct, week_reset}. A window is named by its `window_minutes`, never by its place
    (a plan may put the week window in `primary`); one without a length is not guessed."""
    out = dict.fromkeys(("five_h_pct", "five_h_reset", "week_pct", "week_reset"))
    rl = rate_limits if isinstance(rate_limits, dict) else {}
    num = lambda v: v if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    for win in (rl.get("primary"), rl.get("secondary")):
        if not isinstance(win, dict): continue
        m = num(win.get("window_minutes"))
        name = None if m is None else "week" if m >= WEEK_MIN else "five_h" if m <= FIVE_H_MAX_MIN else None
        if name: out[name + "_pct"], out[name + "_reset"] = num(win.get("used_percent")), num(win.get("resets_at"))
    return out

def codex_run(path):
    """one rollout file -> codex_lines of it, plus `file`."""
    try: lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError: lines = []
    return {"file": Path(path).name, **codex_lines(lines)}

def codex_lines(lines):
    """pure: rollout lines -> {harness: codex, model, effort, input (fresh = input - cached), output, cache_read, at, five_h_pct, five_h_reset,
    week_pct, week_reset}; what they lack is unknown / None."""
    model = effort = at = None; usage = None; windows = codex_windows(None)
    for l in lines:
        try: d = json.loads(l)
        except ValueError: continue
        p = d.get("payload") if isinstance(d, dict) else None
        if not isinstance(p, dict): continue
        if d.get("type") == "turn_context":
            mode = p.get("collaboration_mode") if isinstance(p.get("collaboration_mode"), dict) else {}
            model = p.get("model") or model
            effort = p.get("effort") or p.get("reasoning_effort") or (mode.get("settings") or {}).get("reasoning_effort") or effort
        if p.get("type") == "token_count":
            u = ((p.get("info") or {}).get("total_token_usage")) if isinstance(p.get("info"), dict) else None
            if isinstance(u, dict) and _int(u.get("input_tokens")) is not None and _int(u.get("output_tokens")) is not None:
                cached = _int(u.get("cached_input_tokens")) or 0
                usage = (max(0, u["input_tokens"] - cached), u["output_tokens"], cached)
            if isinstance(p.get("rate_limits"), dict):
                windows, at = codex_windows(p["rate_limits"]), d.get("timestamp") or at
    return {"harness": "codex", "model": known(model), "effort": known(effort), "at": at, **windows, **dict(zip(TOK, usage or (None, None, None)))}
