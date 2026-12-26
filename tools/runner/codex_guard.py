#!/usr/bin/env python3
"""#6177 The hook of a resident factory role that runs on Codex (codex_role.py puts it on the command line of every such session): codex_guard.py <role> <run folder>.
PreToolUse: the same hard stops as on Claude. The commands go through the one guard (.claude/hooks/guard.py: no merge, no push to main, no force, no change of the guard);
on top of it: no reading of secrets, no recording of an owner answer in a turn the owner did not start, no folder delete, no other user.
Fail closed: Codex 0.180 lets a call run when its hook crashes or is late, so every error here ends with exit code 2 (= refused) and an alarm clock ends a slow check.
Codex 0.180 runs no hook for text typed into a program that is already running (its write_stdin tool): a bare shell or interpreter that would read commands from there is refused.
SessionStart records the session for the hand-off (control_sessions.json). UserPromptSubmit and Stop keep the inspector's ask ledger, as on Claude (#2602, #3310)."""
import json, os, re, signal, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / ".claude" / "hooks")]
import guard, scrub

LATE_S = 8      # under the hook's own time limit (codex_role.HOOK_S)
FINAL = "This block is final: do not look for another way. Stop this step, say so in one line and carry on with other work."
# a login folder counts by its name alone (`cd ~/.ssh && cat x`, `grep -r . ~/.ssh`); only its harmless files are open
SECRET = re.compile(r"(?<!\w)\.ssh(?![\w-])(?!/(?:config|known_hosts)(?![\w./-]))|\.credentials|(?<!\w)\.codex(?![\w-])(?!/(?:sessions|config\.toml)(?![\w-]|/\.\.))|\bauth\.json\b|\.config/gh(?![\w-])|\bhosts\.yml\b|\.git-credentials|\.netrc\b|/proc/[^\s/]+/environ|\bgh\s+auth\s+(token|status\b.*(-t\b|--show-token))"
                    rf"|{re.escape(scrub.HOME.name)}/[^\s'\"]*(key|token|secret|\.pem)|\bcd\s[^\n;&|]*{re.escape(scrub.HOME.name)}\b[^\n]*(key|token|secret|\.pem)", re.I)      # the private data folder
ANSWER = re.compile(r"\bowner_q\b.*\b(answered|record_answer)\b|\bqwin\b.*\b(chat[-_]answer|chat[-_]standing|approve|owner_answer)\b", re.S)      # recording the owner's answer opens a gate
OWN = re.compile(r"codex_guard|codex_role|factory-routing|codex-turn")      # this guard, its launcher, the owner's switch, the note of who started the turn (_turn)
READERS = {"cat", "grep", "rg", "head", "tail", "less", "wc", "ls", "diff", "git", "python3", "python"}
DENIED = {"sudo", "su", "doas", "pkexec", "runuser", "setpriv", "bw", "secret-tool", "pass", "keyctl", "printenv", "shred"}
TOOLS = {"update_plan", "view_image"}      # besides commands and patches; any other tool is refused by name

def _bare(tok, i):
    """The program at tok[i] is a shell or an interpreter that would read its commands from the keyboard or a pipe."""
    b, rest = guard.base(tok[i]), tok[i + 1:]
    if b not in guard.SHELLS and not guard.INTERP.fullmatch(b): return False
    return not any(not a.startswith("-") or re.fullmatch(r"-[a-zA-Z]*[cmeV]|--(version|help|eval)(=.*)?", a) for a in rest)

def command(cmd, owner_turn=False):
    """Pure but for guard.check: why this command is refused ('' = it runs)."""
    if why := guard.check(cmd): return why
    if SECRET.search(cmd): return "reading a secret or a login"
    if ANSWER.search(cmd) and not owner_turn: return "recording an owner answer in a turn the owner did not start"
    if "codex-turn" in cmd: return "the note of who started this turn belongs to the guard"      # anywhere, also inside a script or a heredoc
    text = re.sub(r"\$\(|<\(|>\(|[()`]", ";", guard._no_heredocs(cmd))
    for tok in guard.segments(text):
        i = 0
        while i < len(tok) and (guard.ASSIGN.fullmatch(tok[i]) or guard.base(tok[i]) in guard.WRAPPERS - DENIED or tok[i].startswith("-") or re.fullmatch(r"\d+[smh]?", tok[i])): i += 1
        words = {guard.base(t) for t in tok[:i + 1]}
        if words & DENIED: return f"{sorted(words & DENIED)[0]}: another user, a secret tool or a delete"
        if i >= len(tok):
            if [guard.base(t) for t in tok] == ["env"]: return "env shows the whole environment"
            continue
        b, rest = guard.base(tok[i]), tok[i + 1:]
        if _bare(tok, i): return f"a bare {b}: what is typed into it is not checked. Give it a script, -c, or a heredoc"
        if b in ("export", "declare", "typeset", "set") and all(re.fullmatch(r"-[pxg]+", a) for a in rest): return f"{b} shows the whole environment"
        if guard.INTERP.fullmatch(b) and (any("codex_guard" in t for t in rest) or "codex_guard" in cmd and any("<<" in t for t in rest)): return "running the Codex guard by hand (it notes who started the turn)"
        if b == "rm" and any(re.fullmatch(r"-[a-zA-Z]*[rR][a-zA-Z]*|--recursive", a) for a in rest): return "deleting a whole folder"
        if b in guard.SHELLS:
            k = next((k for k, a in enumerate(rest) if re.fullmatch(r"-[a-zA-Z]*c", a)), None)
            if k is not None and rest[k + 1:] and (why := command(rest[k + 1], owner_turn)): return why
        if any(OWN.search(t) for t in tok) and (b not in READERS or any(re.match(r">|--output", t) for t in tok)): return "changing the Codex guard or the owner's switch"
    return ""

def patch(text):
    """Why this patch is refused: it touches the guard, its settings, a secret or the owner's switch."""
    for p in re.findall(r"^\*\*\* (?:(?:Add|Update|Delete) File|Move to): (.+)$", text, re.M):
        if re.search(guard.PROT, p) or OWN.search(p) or SECRET.search(p): return f"{p.strip()} is protected"
    return ""

def _turn(role, runs): return Path(runs) / "roles" / f"{role}-codex-turn.json"

def owner_turn(role, runs):
    try: return json.loads(_turn(role, runs).read_text(encoding="utf-8")).get("owner") is True
    except (OSError, ValueError, AttributeError): return False

def refused(d, role, runs):
    tool, cmd = d.get("tool_name") or "", (d.get("tool_input") or {}).get("command")
    if tool == "Bash" and isinstance(cmd, str): return command(cmd, owner_turn(role, runs))
    if tool == "apply_patch" and isinstance(cmd, str): return patch(cmd)
    return "" if tool in TOOLS else f"the tool {tool or '(no name)'} is not open to a factory role"

def prompt(d, role, runs):
    """A message arrived: is it the owner's own? (the rule of the hand-off: a line of the factory carries its marker). His asks to the inspector are recorded, as on Claude."""
    import atomic_io, handoff
    text = d.get("prompt") or ""
    f = _turn(role, runs); f.parent.mkdir(parents=True, exist_ok=True)
    atomic_io.write_text(f, json.dumps({"owner": bool(text.strip()) and handoff._owner_line({"type": "user", "message": {"content": text}})}))
    if role == "inspector" and text.strip() and not guard.AUTO_HEAD.match(text.strip()) and "SLACK-OWNER-TEXT" not in text[:200]:
        import ask_ledger; ask_ledger.add(text)

def main(argv, stdin=None):
    role, runs = argv
    d = json.loads((stdin or sys.stdin).read()); ev = d.get("hook_event_name")
    if ev == "PreToolUse":
        if why := refused(d, role, runs): print(f"BLOCKED by the guard (#6177): {why}. {FINAL}", file=sys.stderr); return 2
    elif ev == "SessionStart":
        import recover
        t = d.get("transcript_path") or ""
        if t: recover.record_session(runs, role, Path(t).stem, d.get("cwd") or "", harness="codex", transcript=t)
    elif ev == "UserPromptSubmit": prompt(d, role, runs)
    elif ev == "Stop" and role == "inspector":
        import ask_gate
        if r := ask_gate.decide(d, role=role): print(json.dumps(r))
    return 0

if __name__ == "__main__":
    def late(*_): print("BLOCKED by the guard (#6177): the check took too long", file=sys.stderr, flush=True); os._exit(2)
    if hasattr(signal, "SIGALRM"): signal.signal(signal.SIGALRM, late); signal.alarm(LATE_S)
    try: sys.exit(main(sys.argv[1:]))
    except Exception as e: print(f"BLOCKED by the guard (#6177): the check failed ({type(e).__name__}: {e})", file=sys.stderr); sys.exit(2)
