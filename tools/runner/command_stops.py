"""#6177, #6184 The hard stops for one shell command of a harness that is not Claude: the guard's own rules (.claude/hooks/guard.py) and on top of them no reading of
secrets, no other user, no folder delete, no bare shell. One set of rules for the hooks codex_guard.py and agy_guard.py; each adds only what its harness needs.
It is also copied next to agy's hook, so it loads nothing but guard.py."""
import re
import guard

# a login folder counts by its name alone (`cd ~/.ssh && cat x`, `grep -r . ~/.ssh`); only its harmless files are open
SECRET = (r"(?<!\w)\.ssh(?![\w-])(?!/(?:config|known_hosts)(?![\w./-]))|\.credentials|(?<!\w)\.codex(?![\w-])(?!/(?:sessions|config\.toml)(?![\w-]|/\.\.))|\bauth\.json\b|\.config/gh(?![\w-])|\bhosts\.yml\b"
          r"|\.git-credentials|\.netrc\b|/proc/[^\s/]+/environ|\bgh\s+auth\s+(token|status\b.*(-t\b|--show-token))")
DENIED = {"sudo", "su", "doas", "pkexec", "runuser", "setpriv", "bw", "secret-tool", "pass", "keyctl", "printenv", "shred"}

def bare(tok, i):
    """The program at tok[i] is a shell or an interpreter that would read its commands from the keyboard or a pipe."""
    b, rest = guard.base(tok[i]), tok[i + 1:]
    if b not in guard.SHELLS and not guard.INTERP.fullmatch(b): return False
    return not any(not a.startswith("-") or re.fullmatch(r"-[a-zA-Z]*[cmeV]|--(version|help|eval)(=.*)?", a) for a in rest)

def command(cmd, secret, text_rule=lambda cmd: "", word_rule=lambda tok, b, rest, cmd: ""):
    """Pure but for guard.check: why this command is refused ('' = it runs). secret = the harness's own pattern of secret places; text_rule sees the whole command,
    word_rule each simple command in it (its words, the program, the rest)."""
    if why := guard.check(cmd): return why
    if secret.search(cmd): return "reading a secret or a login"
    if why := text_rule(cmd): return why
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
        if bare(tok, i): return f"a bare {b}: what is typed into it is not checked. Give it a script, -c, or a heredoc"
        if b in ("export", "declare", "typeset", "set") and all(re.fullmatch(r"-[pxg]+", a) for a in rest): return f"{b} shows the whole environment"
        if b == "rm" and any(re.fullmatch(r"-[a-zA-Z]*[rR][a-zA-Z]*|--recursive", a) for a in rest): return "deleting a whole folder"
        if b in guard.SHELLS:
            k = next((k for k, a in enumerate(rest) if re.fullmatch(r"-[a-zA-Z]*c", a)), None)
            if k is not None and rest[k + 1:] and (why := command(rest[k + 1], secret, text_rule, word_rule)): return why
        if why := word_rule(tok, b, rest, cmd): return why
    return ""
