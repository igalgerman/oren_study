#!/usr/bin/env python3
"""#6177 The hook of a resident factory role that runs on Codex (codex_role.py puts it on the command line of every such session): codex_guard.py <role> <run folder>.
PreToolUse: the same hard stops as on Claude. The commands go through the one guard (.claude/hooks/guard.py: no merge, no push to main, no force, no change of the guard);
on top of it: no reading of secrets, no recording of an owner answer at all (role_switch.NO_ANSWER), no folder delete, no other user.
Fail closed: Codex 0.180 lets a call run when its hook crashes or is late, so every error here ends with exit code 2 (= refused) and an alarm clock ends a slow check.
Codex 0.180 runs no hook for text typed into a program that is already running (its write_stdin tool): a bare shell or interpreter that would read commands from there is refused.
SessionStart records the session for the hand-off (control_sessions.json). UserPromptSubmit and Stop keep the inspector's ask ledger, as on Claude (#2602, #3310)."""
import json, os, re, signal, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / ".claude" / "hooks")]
import command_stops, guard, role_switch, scrub

LATE_S = 8      # under the hook's own time limit (codex_role.HOOK_S)
FINAL = "This block is final: do not look for another way. Stop this step, say so in one line and carry on with other work."
# the shared secret places (command_stops.py) and the private data folder
SECRET = re.compile(command_stops.SECRET + rf"|{re.escape(scrub.HOME.name)}/[^\s'\"]*(key|token|secret|\.pem)|\bcd\s[^\n;&|]*{re.escape(scrub.HOME.name)}\b[^\n]*(key|token|secret|\.pem)", re.I)
ANSWER = re.compile(r"\bowner_q\b.*\b(answered|record_answer)\b|\bqwin\b.*\b(chat[-_]answer|chat[-_]standing|approve|owner_answer)\b", re.S)      # recording the owner's answer opens a gate
RECORD = re.compile(r"\bqwin(_standing|_chat)?\.json\b")      # the owner's approvals as the merge gate reads them. The text of a command is no full stop (a wildcard, a script): role_switch.held is
OWN = re.compile(r"codex_guard|codex_role|command_stops|factory-routing")      # this guard, its rules, its launcher, the owner's switch
READERS = {"cat", "grep", "rg", "head", "tail", "less", "wc", "ls", "diff", "git", "python3", "python"}
TOOLS = {"update_plan", "view_image"}      # besides commands and patches; any other tool is refused by name

def _text(cmd): return "recording an owner answer: " + role_switch.NO_ANSWER if ANSWER.search(cmd) or RECORD.search(cmd) else ""

def _words(tok, b, rest, cmd):
    if guard.INTERP.fullmatch(b) and (any("codex_guard" in t for t in rest) or "codex_guard" in cmd and any("<<" in t for t in rest)): return "running the Codex guard by hand"
    if any(OWN.search(t) for t in tok) and (b not in READERS or any(re.match(r">|--output", t) for t in tok)): return "changing the Codex guard or the owner's switch"
    return ""

def command(cmd):
    """Pure but for guard.check: why this command is refused ('' = it runs)."""
    return command_stops.command(cmd, SECRET, _text, _words)

def patch(text):
    """Why this patch is refused: it touches the guard, its settings, a secret, the owner's switch or the records of his approvals."""
    for p in re.findall(r"^\*\*\* (?:(?:Add|Update|Delete) File|Move to): (.+)$", text, re.M):
        if RECORD.search(p): return "recording an owner answer: " + role_switch.NO_ANSWER
        if re.search(guard.PROT, p) or OWN.search(p) or SECRET.search(p): return f"{p.strip()} is protected"
    return ""

def refused(d):
    tool, cmd = d.get("tool_name") or "", (d.get("tool_input") or {}).get("command")
    if tool == "Bash" and isinstance(cmd, str): return command(cmd)
    if tool == "apply_patch" and isinstance(cmd, str): return patch(cmd)
    return "" if tool in TOOLS else f"the tool {tool or '(no name)'} is not open to a factory role"

def prompt(d, role):
    """A message arrived: the owner's asks to the inspector are recorded, as on Claude."""
    text = d.get("prompt") or ""
    if role == "inspector" and text.strip() and not guard.AUTO_HEAD.match(text.strip()) and "SLACK-OWNER-TEXT" not in text[:200]:
        import ask_ledger; ask_ledger.add(text)

def main(argv, stdin=None):
    role, runs = argv
    d = json.loads((stdin or sys.stdin).read()); ev = d.get("hook_event_name")
    if ev == "PreToolUse":
        if why := refused(d): print(f"BLOCKED by the guard (#6177): {why}. {FINAL}", file=sys.stderr); return 2
    elif ev == "SessionStart":
        import recover
        t = d.get("transcript_path") or ""
        if t: recover.record_session(runs, role, Path(t).stem, d.get("cwd") or "", harness="codex", transcript=t)
    elif ev == "UserPromptSubmit": prompt(d, role)
    elif ev == "Stop" and role == "inspector":
        import ask_gate
        if r := ask_gate.decide(d, role=role): print(json.dumps(r))
    return 0

if __name__ == "__main__":
    def late(*_): print("BLOCKED by the guard (#6177): the check took too long", file=sys.stderr, flush=True); os._exit(2)
    if hasattr(signal, "SIGALRM"): signal.signal(signal.SIGALRM, late); signal.alarm(LATE_S)
    try: sys.exit(main(sys.argv[1:]))
    except Exception as e: print(f"BLOCKED by the guard (#6177): the check failed ({type(e).__name__}: {e})", file=sys.stderr); sys.exit(2)
