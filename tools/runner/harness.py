"""#6179 The harness registry: one contract, one adapter per harness (the tool that runs a model: Claude Code, Codex, Antigravity). docs/agents/providers.md, "Add a harness".
Which provider does a step is decided in providers.py; how a harness is started, read and checked is said only here. A harness that lacks an item is never picked;
a provider with no adapter is refused with one alarm, never treated as Claude. Claude is the backup: what a chosen harness cannot run, Claude runs.
An item is "module:function" (loaded only when it is called), several in a tuple, or plain data."""
import functools, importlib

BACKUP = "claude"      # its steps are started by the runner itself; every other harness is started through its `start`
SHAPES = ("one-shot", "task", "resident")      # one model call | one issue from start to RESULT | a session that stays open (a role)
STEP_SHAPE = {"worker": "task", "reviewer": "task", "tester": "task", "approver": "one-shot", "groomer": "one-shot", "checkers": "one-shot"}      # the shape each routed step needs
ITEMS = ("start",             # (n, entry, cfg) -> (exit code or None = not ended in time, output): an unattended run of issue n, one that never waits on a question
         "ask",               # (prompt, **call) -> (kind, text, tokens, detail): one model call (model_call.py); kind "ok" = a whole answer, else as error_class. Only for the shape one-shot
         "result",            # (exit code, output) -> the PR of a run that really finished, else None
         "error_class",       # (exit code, output) -> (kind, why): a kind of providers.BLOCK_MIN blocks the provider, "task" = only this task
         "usage",             # (runs folder) -> {pct, at, reset} of its plan week; pct None = unknown; never raises
         "hard_stops",        # () -> the names of the hard stops that do not hold now, [] = all hold (#6182): asked before every start, a failing one is never started.
                              # Claude's is the guard hook itself: it runs inside every session, before each command
         "permissions",       # {mode: the unattended permission setup its start really passes}; config.toml must name the same
         "instructions",      # what hands it the task and the repo's rules
         "record",            # what reads model, effort and tokens of a run for the run log
         "upkeep",            # install, update and login check
         "private_ok",        # True | False: may it see private data
         "shapes")            # which of SHAPES it can run

ADAPTERS = {
    "claude": {"start": ("remote:start", "runner:agent"), "ask": "claude_call:ask", "result": "remote:state_from", "error_class": ("login_watch:is_login_error", "runner:limit_requeue", "runner:refusal_pauses"),
               "usage": "providers:claude_usage", "hard_stops": "guard:check", "permissions": {"online": "bypassPermissions", "local": "auto"},
               "instructions": ("runner:remote_worker_prompt", "runner:worker_prompt"), "record": "run_facts:stat_fields", "upkeep": ("tool_update:tick", "login_watch:tick"),
               "private_ok": True, "shapes": SHAPES},
    "codex": {"start": "provider_run:codex", "ask": "codex_call:ask", "result": "provider_run:codex_result", "error_class": "provider_run:codex_error",
              "usage": "providers:codex_usage", "hard_stops": "codex_launch:hard_stops", "permissions": {"local": "never/workspace-write"},
              "instructions": ("codex_task:prompt", "codex_task:generated"), "record": "run_facts:codex_lines", "upkeep": ("tool_update:tick", "provider_run:not_set_up"),
              "private_ok": False, "shapes": ("one-shot", "task")},
    "agy": {"start": "provider_run:agy", "result": "provider_run:codex_result", "error_class": "provider_run:agy_error",      # #6185 the Antigravity CLI, docs/agents/antigravity.md
            "usage": "providers:agy_usage", "hard_stops": "agy_safety:hard_stops", "permissions": {"local": "proceed-in-sandbox"},
            "instructions": ("codex_task:prompt", "codex_task:generated"), "record": "agy_task:tokens", "upkeep": ("tool_update:tick", "agy_launch:failing"),
            "private_ok": False, "shapes": ("task",)},
}

def lacks(name, step=""):
    """pure: what `name` misses for the step ([] = nothing; no step = the adapter itself). False is an answer (private_ok), an empty item is not."""
    a = ADAPTERS.get(name)
    if a is None: return ["adapter"]
    out = [i for i in ITEMS if a.get(i) is not False and not a.get(i) and (i != "ask" or "one-shot" in (a.get("shapes") or ()))]
    return out + ([f"shape for {step}"] if step and STEP_SHAPE.get(step) not in (a.get("shapes") or ()) else [])

def resolve(ref):
    mod, _, fn = ref.partition(":")
    return getattr(importlib.import_module(mod), fn)

def call(name, item, *args, **kw): return resolve(ADAPTERS[name][item])(*args, **kw)

def others(): return [k for k in ADAPTERS if k != BACKUP]

def unsafe(name):
    """#6182 -> the hard stops of `name` that do not hold, [] = all hold. A check that breaks or gives no list proves nothing, so it does not pass.
    Raises safety_box.Busy when its other run is going: nothing could be checked."""
    import safety_box
    try: got = call(name, "hard_stops")
    except safety_box.Busy: raise
    except safety_box.Refused as e: return [str(e)]
    except Exception as e: return [f"its check broke ({type(e).__name__})"]
    return [str(x) for x in got] if isinstance(got, (list, tuple)) else ["its check gave no answer"]

def start(name, n, entry, cfg):
    """The one way the router starts a harness: only when its hard stops hold. -> what the adapter's `start` gives, or (a kind of providers.BLOCK_MIN, why) = not started."""
    import safety_box
    try: bad = unsafe(name)
    except safety_box.Busy as e: return "busy", str(e)
    return ("unsafe", "; ".join(bad)) if bad else call(name, "start", n, entry, cfg)

def starts(): return {k: functools.partial(start, k) for k in others()}
