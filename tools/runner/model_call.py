"""#6180 The ONE seam of a one-shot model call: a prompt in, a whole answer out. Every step that asks a model once asks here (test_model_call.py walks tools/ for a direct start).
The owner's row in config.toml [role_routing] says which harness answers for approver, groomer and checkers: "claude" (the default: the model and effort the step names),
"claude:<model>[:<effort>]", "<harness>", "<harness>:<model>[:<effort>]". Whatever goes wrong with the chosen harness, the same call runs on Claude, with one journal line.
docs/agents/providers.md, "One model call"."""
import re, time
from pathlib import Path
from typing import NamedTuple
import harness as HN, providers as P, provider_run as PR

VALUE = re.compile(r"([a-z][a-z0-9_-]*)(?::([a-z0-9][a-z0-9._-]*))?(?::([a-z]+))?")
EMPTY = "empty answer"

class Answer(NamedTuple):
    ok: bool             # True only for a whole answer; a gate passes on nothing else
    text: str            # the answer, or in a few words why there is none (never a word of the prompt or of an answer)
    tokens: int = 0
    by: str = HN.BACKUP
    detail: str = ""     # what the program said when it failed, scrubbed; a step with private data leaves it out of its log
    @property
    def why(self): return f"{self.text}: {self.detail}" if self.detail else self.text

def row(c, step):
    """pure: the owner's row -> (harness, model, effort), '' = not named. No row, or one that cannot be read = Claude as the step names it."""
    m = VALUE.fullmatch(str(((c or {}).get("role_routing") or {}).get(step, HN.BACKUP)))
    return tuple(x or "" for x in m.groups()) if m and m[1] != "router" else (HN.BACKUP, "", "")

def _cfg():
    try: return P.cfg()
    except Exception: return {}      # an unreadable config: Claude, as before

def named(c, tool, model, effort):
    """pure: the row's model and effort if the provider table has them ('' = not named, or not to be used: haiku is the owner's floor, #714)."""
    has = (((c.get("providers") or {}).get(tool) or {}).get("models") or {}).get(model) if model != "haiku" else None
    return (model, effort if effort in has else "") if has else ("", "")

def pick(c, step, tool, m, e, model, effort, runs, now):
    """The chosen harness's entry for this call -> (entry, '') | (None, why it cannot answer now). No model in the row: the lowest grade that is as good as the Claude model it
    stands in for, else its strongest: the owner chose the harness."""
    if HN.lacks(tool, step): return None, "adapter"
    if tool in P.gated(c, runs, now): return None, "pc"
    live = P._load(Path(runs or P.RUNS) / "grades.json", {})
    pool = [x for x in P.usable(c, P.state(runs), P.usage_now(runs, now, read=None), step, now, live) if x["provider"] == tool and (not m or x["model"] == m) and (not e or x["effort"] == e)]
    if not pool: return None, "refused"
    need = P.grade_of(c, f"{model}.{effort}", live) or 0
    return min([x for x in pool if x["grade"] >= need] or [max(pool, key=lambda x: x["grade"])], key=lambda x: x["grade"]), ""

def gate(tool, runs):
    """#6182: a one-shot call is a start too -> (kind, why) = the harness is not started, None = its hard stops hold."""
    import safety_box
    try: bad = "; ".join(HN.unsafe(tool))
    except safety_box.Busy as e: return "busy", str(e)
    PR.note_unsafe(tool, bad, runs, _tell)
    return ("unsafe", bad) if bad else None

def _tell(text):
    import runner
    runner.tell_orchestrator(text)

def run(tool, prompt, *, private, runs=None, **call):
    """The one place a harness gets a prompt -> (kind, text, tokens, detail), kind as in harness.py `ask`. Private data goes only to a harness marked safe for it, the backup too;
    a prompt with a private name in it is private whatever the step says."""
    if HN.ADAPTERS[tool].get("private_ok") is not True:
        import scrub
        if private or scrub.scrub_all(prompt) != prompt: return "private", f"{tool} may not see private data", 0, ""
    if tool != HN.BACKUP and (held := gate(tool, runs)): return (*held, 0, "")
    kind, text, tokens, detail = HN.call(tool, "ask", prompt, **call)
    return (kind, text, tokens, detail) if kind != "ok" or (text or "").strip() else ("task", EMPTY, tokens, "")

def ask(prompt, *, step, entity, model, effort, private, needs="text", flags=(), timeout=600, cwd=None, plan_only=False, c=None, runs=None, now=None):
    """One model call -> Answer. step = its row ('' = always Claude: a step that measures or is set to Claude itself); entity = its name in the usage log; model, effort = what Claude
    runs it with; private = it sees private data (the prompt, or what its commands read); needs = what it does beside the prompt: "text" nothing | "repo" reads this repo's files |
    "commands" runs the commands `flags` allow. flags, plan_only are Claude's own (claude_call.py). It can take a bit over twice `timeout`: the chosen harness, then Claude."""
    c = (_cfg() if step else {}) if c is None else c
    tool, m, e = row(c, step) if step else (HN.BACKUP, "", "")
    m, e = named(c, tool, m, e) if tool in (c.get("providers") or {}) else ("", "")
    call = dict(entity=entity, private=private, needs=needs, timeout=timeout, cwd=cwd)
    if tool != HN.BACKUP:
        now = time.time() if now is None else now
        try:
            x, why = pick(c, step, tool, m, e, model, effort, runs, now)
            if x:
                kind, text, tokens, detail = run(tool, prompt, model=x["model"], effort=x["effort"], c=c, step=step, runs=runs, **call)
                if kind == "ok": P.clear_block(tool, x["mode"], runs); return Answer(True, text, tokens, tool)
                if kind in P.BLOCK_MIN: P.note_block(tool, x["mode"], kind, text, runs, now)
                why = kind
        except Exception: why = "error"      # whatever broke, Claude answers
        PR.moved(0, tool, HN.BACKUP, why, runs, step)
        m = e = ""
    kind, text, tokens, detail = run(HN.BACKUP, prompt, model=m or model, effort=e or effort, flags=flags, plan_only=plan_only, **call)
    return Answer(kind == "ok", text, tokens, HN.BACKUP, _clean(detail))

def _clean(t):
    try: import scrub; return " ".join(scrub.scrub_all(str(t or "")).split())[:160]
    except Exception: return ""
