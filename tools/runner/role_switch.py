#!/usr/bin/env python3
"""#6177 Which tool runs each step of the factory: the owner's rows ([role_routing]). Read only: agents see the rows here, only tools/owner_scripts/6177_role_switch.py
(root) writes them (localcfg.OWNER_FILE). A row = "claude" | "<tool>" | "<tool>:<model>" | "<tool>:<model>:<effort>" | "router" (worker, reviewer, tester).
A tool that cannot run a step now: Claude does it (the backup). docs/agents/providers.md.
Usage: python3 tools/runner/role_switch.py [show] | missing <role> <value>   (exit 1 + what is missing before the role may run there)"""
import re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESIDENT = ("inspector", "orchestrator", "inbox", "executor")      # a session that stays (recover.CONTROL)
TASK = ("worker", "reviewer", "tester")                            # one run per task (providers.ROLES)
ONE_SHOT = ("approver", "groomer", "checkers")                     # one model call (#6180)
ROLES = RESIDENT + TASK + ONE_SHOT
VALUE = re.compile(r"([a-z][a-z0-9_-]*)(?::([a-z0-9][a-z0-9._-]*))?(?::([a-z]+))?")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
# nothing a Codex role cannot write tells that the owner started a turn: it records no answer of his, and the step that does (the inspector) stays on Claude
NO_ANSWER = "a role on Codex records no owner answer (no proof of an owner turn that the role cannot write)"

# the merge gate believes local files (.runs/qwin_standing.json, qwin_chat.json, qwin.json) that every role's user can write, and the guard only reads a command's text:
# until they are kept where the role cannot write, no role that stays runs on Codex
RECORDS = "a role on Codex could write the local records of the owner's approvals itself (qwin_standing.json, qwin_chat.json, qwin.json): refused until they are kept where the role cannot write"

def held(role):
    """Why a role that stays may not run on Codex at all now, whatever its proof says ('' = its proof decides). Asked by the switch, by every start and by the watchdog."""
    return NO_ANSWER if role == "inspector" else RECORDS if role in RESIDENT else ""

def parse(v):
    """'codex:sol:high' -> ('codex', 'sol', 'high'); a part that is not given is ''. None = no value."""
    m = VALUE.fullmatch(v) if isinstance(v, str) else None
    return tuple(x or "" for x in m.groups()) if m else None

def row(c, role): return parse(((c or {}).get("role_routing") or {}).get(role, "claude")) or ("claude", "", "")

def refresh(cfg):
    """The watchdog runs for days: the owner's rows as the files say now go into its settings. An unreadable file changes nothing."""
    try:
        import localcfg; rows = localcfg.load().get("role_routing")
        if isinstance(rows, dict): cfg["role_routing"] = rows
    except (OSError, ValueError): pass

def _resident(role, c):
    import codex_role
    return codex_role.missing(role, c)

def missing(role, value, c, resident=None):
    """What is not there yet before `role` may run on `value` ([] = it may). resident(role, c) = the real check of a resident role on another tool than Claude."""
    p = parse(value)
    if role not in ROLES: return [f"{role} is no step of the factory ({', '.join(ROLES)})"]
    if not p: return [f"{value} is not a value: claude, codex, codex:<model>, codex:<model>:<effort>, or router"]
    tool, model, effort = p
    if (tool, model) == ("claude", ""): return []
    if tool == "codex" and (why := held(role)): return [why]
    if tool == "router": return [] if role in TASK and not model else [f"router is only for {', '.join(TASK)}, not for {role}"]
    import providers as P
    t = (c.get("providers") or {}).get(tool)
    if not t: return [f"{tool} is not in the provider table"]
    if not t.get("enabled"): return [f"{tool} is off on this machine (its provider row or its setup)"]
    out = []
    if model == "haiku" or model and model not in t.get("models", {}): out.append(f"{model} is not a model {tool} may use here ({', '.join(m for m in t.get('models', {}) if m != 'haiku')})")
    elif effort and effort not in t["models"][model]: out.append(f"{model} has no effort {effort} here ({', '.join(t['models'][model])})")
    if role in RESIDENT: return out + ((resident or _resident)(role, {**c, "role_routing": {role: value}}) if tool != "claude" and not out else [])
    if role not in t.get("roles", P.ROLES): out.append(f"{tool} cannot do the {role} step yet: it is not in `roles` of [providers.{tool}]")
    if not any(P.allowed(tool, t, m) for m in P.modes(t)): out.append(f"{tool} has no setup that holds the hard stops without a question (`permissions` of [providers.{tool}])")
    return out

def _standing_in(role, c):
    import codex_role
    return codex_role.why_not(role, c)

def view(c=None, why=None):
    """The board's rows: every step, its value, and why Claude stands in for a resident role now ('' = it does not)."""
    if c is None:
        import providers; c = providers.cfg()
    out = []
    for r in ROLES:
        tool, model, effort = row(c, r)
        w = ""
        if r in RESIDENT and tool != "claude":
            try: w = (why or _standing_in)(r, c)
            except Exception as e: w = f"unknown ({type(e).__name__})"
        out.append({"role": r, "tool": tool, "model": model, "effort": effort, "why": w})
    return out

def main(argv):
    import providers as P
    if argv[:1] == ["missing"] and len(argv) == 3:
        m = missing(argv[1], argv[2], P.cfg()); print("\n".join(m)); return 1 if m else 0
    if argv not in ([], ["show"]): print(__doc__); return 2
    for x in view(): print(f"{x['role']:<13}" + ":".join(v for v in (x["tool"], x["model"], x["effort"]) if v) + (f"   Claude stands in: {x['why']}" if x["why"] else ""))
    return 0

if __name__ == "__main__":
    sys.path.insert(0, str(HERE)); sys.exit(main(sys.argv[1:]))
