#!/usr/bin/env python3
"""#800: PreToolUse guard for Bash and PowerShell (replaces block-dangerous-git.sh). Parses the command (no regex over raw JSON).
Blocks: merge commands (`gh pr merge`, REST/GraphQL merge and auto-merge calls), every git push whose target is main/master in any
refspec form (main, +main, HEAD:main, HEAD:refs/heads/main, refs/heads/main, :main = delete), forced pushes, mass pushes,
a push with no refspec while the current branch is main/master, deleting main, git clean -x.
Allows lane/<n> pushes (also HEAD:lane/<n>), gh pr create, gh pr comment. Exit 2 = blocked (message on stderr).
#4493: a block is final, so the same step may not get through another way: behind a wrapper (env, timeout, xargs, nice, sudo ...), `eval`, a `$(...)`
substitution or subshell, an inline script (python -c, node -e, a heredoc), a `gh alias`, a GraphQL file, a variable or wildcard refspec, `--repo`,
`--no-verify`, a changed hooks path, or by changing the guard, its settings, the hooks or the lane A mark itself. The message tells the agent to stop and report.
#1860 lane A (owner order, read-only): on UserPromptSubmit a task with the lane A mark (tools/runner/owner_order.LANE_A_MARK)
marks the session; from then on every PreToolUse call that writes (owner_order.hook_refuses: Edit/Write/Agent, git push/commit,
scripts, redirects ...) is blocked. The report comment and reads pass; #5134: over REST (`gh api`) only a new comment on the order's own issue,
read from the task and kept with the mark. The mark lives in a temp folder per session id.
#5345: the inspector's main session may not wait on slow work: filing and sub-agents run in the background, any other foreground command for 15 s at most."""
import ast, json, os, re, shlex, subprocess, sys, tempfile
from pathlib import Path

PROTECTED = ("main", "master")
SPLIT = re.compile(r"\|\||&&|[;|&\n]")
MERGE_API = re.compile(r"(/merge\b|auto_merge|mergePullRequest|enablePullRequestAutoMerge|merge_pull_request)", re.I)

def segments(cmd):
    for part in SPLIT.split(cmd):
        part = part.strip().strip("()`{}")
        if not part: continue
        try: yield shlex.split(part, posix=True)
        except ValueError: yield part.split()

def strip_ref(r):
    r = r.lstrip("+")
    for p in ("refs/heads/", "heads/"):
        if r.startswith(p): r = r[len(p):]
    return r

def is_protected_dst(spec):
    dst = spec.split(":", 1)[1] if ":" in spec else spec          # `src:dst` -> dst; a bare name is its own target
    return strip_ref(dst) in PROTECTED

def current_branch():
    try: return subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception: return ""

def git_args(tok):
    """tokens after `git`, minus global options -> (subcommand, args)."""
    return git_parts(tok)[:2]

def git_parts(tok):
    """tokens after `git` -> (subcommand, args, the values of `-c k=v` options)."""
    i, cvals = 0, []
    while i < len(tok):
        t = tok[i]
        if t in ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"):
            if t in ("-c", "--config-env") and i + 1 < len(tok): cvals.append(tok[i + 1])
            i += 2; continue
        if t.startswith("-"): i += 1; continue
        return t, tok[i + 1:], cvals
    return "", [], cvals

PUSH_VALUE_FLAGS = ("-o", "--push-option", "--receive-pack", "--exec", "--repo")   # these take the next word as their value
HOOKS_OK = ".githooks"        # the one hooks path FLOW.md names

def hooks_path_change(key_value):
    """`core.hooksPath=<x>` (a -c option) where x is not the repo's own .githooks."""
    k, _, v = key_value.partition("=")
    return k.strip().lower() == "core.hookspath" and v.strip() != HOOKS_OK

def check_git(tok, branch=current_branch):
    sub, args, cvals = git_parts(tok)
    if any(hooks_path_change(c) for c in cvals): return "changing the git hooks path (the pre-push hook is a guard)"
    if sub == "push":
        flags, pos, repo, i = [], [], False, 0
        while i < len(args):
            a = args[i]
            if a in PUSH_VALUE_FLAGS: repo = repo or a == "--repo"; i += 2; continue
            if a.startswith("--repo="): repo = True
            if a.startswith("-") and a != "-": flags.append(a)
            else: pos.append(a)
            i += 1
        if "--no-verify" in flags: return "push without its hooks (--no-verify)"
        if any(f in ("-f", "--mirror", "--all", "--prune") or f.startswith("--force") or re.fullmatch(r"-[a-zA-Z]*f[a-zA-Z]*", f) for f in flags):
            return "forced or mass push"
        refs = pos if repo else pos[1:]
        if any(f in ("-d", "--delete") for f in flags) and any(strip_ref(p) in PROTECTED for p in refs): return "deleting main"
        for r in refs:
            if r.startswith("+"): return "forced push (+refspec)"
            if re.search(r"[*?\[]", r): return "push with a wildcard refspec"
            dst = strip_ref(r.split(":", 1)[1] if ":" in r else r)
            if re.search(r"[$`]", r) and not re.match(r"(?:lane|claude)/", dst): return "push to a branch the guard cannot read (a variable): write the lane/<n> name out"
            if is_protected_dst(r): return "push to the protected branch"
        if (not refs or "HEAD" in refs) and branch() in PROTECTED: return "push of the protected branch"
    elif sub == "branch" and any(a in ("-D", "-d", "--delete") for a in args) and any(strip_ref(a) in PROTECTED for a in args):
        return "deleting main"
    elif sub == "branch" and any(a in ("-f", "--force", "-m", "-M", "--move", "-c", "-C", "--copy") for a in args) and any(strip_ref(a) in PROTECTED for a in args):
        return "rewriting main"
    elif sub == "update-ref" and any(strip_ref(a) in PROTECTED for a in args if not a.startswith("-")):
        return "rewriting main"
    elif sub == "config":
        pos = [a for a in args if not a.startswith("-")]
        if pos and pos[0].lower() == "core.hookspath" and (("--unset" in args) or (len(pos) > 1 and pos[1] != HOOKS_OK)): return "changing the git hooks path (the pre-push hook is a guard)"
    elif sub == "clean" and any(re.fullmatch(r"-[a-zA-Z]*[xX][a-zA-Z]*", a) for a in args):
        return "git clean -x (deletes ignored files such as .env)"
    return ""

def check_gh(tok):
    pos, i = [], 1
    while i < len(tok):
        if tok[i] in ("-R", "--repo", "--hostname"): i += 2; continue
        if not tok[i].startswith("-"): pos.append(tok[i])
        i += 1
    if pos[:2] == ["pr", "merge"]: return "gh pr merge"
    if pos[:2] in (["alias", "set"], ["alias", "import"]): return "gh alias (an alias could hide a blocked command)"
    if pos[:1] == ["api"] and any(MERGE_API.search(t) for t in tok[2:]) and not api_is_read(tok): return "merge via the API"
    if pos[:1] == ["api"] and any(MERGE_API.search(c) for c in api_files(tok)): return "merge via the API (in a file)"
    return ""

def api_files(tok):
    """#4493: the text of the files a `gh api` call reads its query or body from (`-f query=@file`, `--input file`): a merge may hide there."""
    names = []
    for i, t in enumerate(tok):
        m = re.fullmatch(r"[\w.-]+=@(.+)", t)
        if m: names.append(m.group(1))
        elif t == "--input" and i + 1 < len(tok): names.append(tok[i + 1])
        elif t.startswith("--input="): names.append(t[len("--input="):])
    out = []
    for n in names:
        try: out.append(Path(n).read_text(encoding="utf-8", errors="replace")[:1_000_000])
        except OSError: pass
    return out

def api_is_read(tok):
    """#1058: a `gh api` call is a read when it has no body flag and its method is GET (or unset): naming auto_merge in a jq filter is fine."""
    for i, t in enumerate(tok):
        # any short cluster holding f/F (-f, -F, -if ...) or a long body flag is a write
        if re.match(r"-[a-zA-Z]*[fF]", t) or re.match(r"--(field|raw-field|input)", t): return False
        m = re.fullmatch(r"(?:-[a-zA-Z]*X|--method)=?(\S*)", t)  # -X, -iX, -XPUT, -iXPUT, --method[=]M
        if m:
            v = m.group(1) or (tok[i + 1] if i + 1 < len(tok) else "")
            if v.upper() != "GET": return False
    return True

# ---------- #4493: no way round a block ----------
ASSIGN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=.*")
WRAPPERS = {"env", "sudo", "doas", "command", "builtin", "exec", "nohup", "time", "timeout", "nice", "ionice", "stdbuf", "xargs", "setsid", "chrt", "taskset", "unbuffer", "script", "watch"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "pwsh", "powershell"}
INTERP = re.compile(r"(python[\d.]*|node|nodejs|perl|ruby|php|deno|bun)")
OWN_SETTINGS = re.compile(r"(?:LANE_A_MARKS|CLAUDE_PROJECT_DIR)(?:=|$)")
PROT = r"(?:\.claude/(?:hooks|settings)|\.githooks|claude-lane-a|LANE_A_MARKS)"          # the guard, its settings, the hooks, the lane A marks
TAMPER_REDIR = re.compile(r">>?\s*['\"]?[^\s'\"<>|;&]*" + PROT)
MUTATORS = {"rm", "mv", "cp", "chmod", "chown", "chattr", "tee", "truncate", "ln", "dd", "install", "unlink", "rmdir", "shred", "rsync", "patch"}
# #5118/#5175: the push patterns do not read past a later `gh` or read-only git command (its -f or `main` is its own, not the push's)
_NOT_LATER = (r"(?:(?!(?:&&|\|\||[;|&])[ \t]*(?:gh[ \t]+(?:api|pr[ \t]+(?:create|view|list|checks|edit))|"
              r"git[ \t]+(?:fetch|log|diff|status|show|merge|merge-base|rev-list|rev-parse|checkout|switch|pull))\b)[^\n]){0,80}?")
INLINE_BAD = [(re.compile(r"\bpr(?!\}[ \t]*[(;]merge-OK[);])\W+merge\b"), "gh pr merge"),   # #5135: `{pr} (merge-OK)` is the owner gate's message, not a merge
              (re.compile(r"\bpush\b" + _NOT_LATER + r"(?<![\w/.-])(?:main|master)\b"), "push to the protected branch"),
              (re.compile(r"\bpush\b[^\n]{0,80}?(?:--force|--mirror)"), "forced or mass push"),
              (re.compile(r"\bpush\b(?:(?!(?:&&|\|\||[;|&])[ \t]*gh[ \t]+api\b)[^\n]){0,80}?\s-f\b"), "forced or mass push")]

# ---------- #5076/#5311: a heredoc that is only data ----------
# Only a QUOTED heredoc (the shell expands nothing in it), with a known consumer and nothing but harmless commands after it, is left out of
# the reading. Every doubt = today's behaviour: the whole text is read.
HEREDOC = re.compile(r"<<[ \t]*(['\"])(\w+)\1([^\n]*)\n(?:(.*?)\n)??\2[ \t]*(?=\n|$)", re.S)
TO_DOC = re.compile(r"[ \t]*>>?[ \t]*[\w./-]+\.(?:md|txt)[ \t]*")                        # a document: nothing runs it
AFTER_OK = re.compile(r"[ \t]*(?:\)\"?[ \t]*)?(?:(?:--?[\w-]+(?:[ \t]+[\w./-]+)?(?:[ \t]+|$))*|git[ \t]+(?:add|status|diff)\b[ \t\w./-]*)")
TEXT_FLAG = re.compile(r"(?:gh[ \t]+(?:pr|issue)[ \t]+(?:create|comment|edit)|git[ \t]+commit)\b[^\n`$]*[ \t](?:--body|--title|-m|--message)[ \t]+\"\$\($")
BODY_FILE = re.compile(r"gh[ \t]+(?:pr|issue)[ \t]+(?:create|comment|edit)\b[^\n`$]*[ \t](?:--body-file|-F)[ \t]+-")
PY_STDIN = re.compile(r"python[\d.]*(?:\.exe)?(?:[ \t]+-)?")
PY_MODULES = {"pathlib", "re", "json"}
PY_BANNED = {"os", "sys", "system", "popen", "subprocess", "modules", "builtins", "exec", "eval", "compile", "getattr", "setattr", "globals", "locals", "vars", "breakpoint"}

def inert_python(src):
    """A script that can only read, change and write files: it imports pathlib/re/json only and names nothing that could run a command."""
    try: tree = ast.parse(src)
    except (SyntaxError, ValueError): return False
    for n in ast.walk(tree):
        if isinstance(n, ast.Import): names, mods = [], [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom): names, mods = [a.name for a in n.names], [n.module]
        else: names, mods = [getattr(n, "id", None) or getattr(n, "attr", None) or ""], []
        if any(m not in PY_MODULES for m in mods) or any(x in PY_BANNED or x.startswith("__") or x == "*" for x in names): return False
    return True

def drop_data_heredoc(cmd):
    """-> the command without its heredoc when that body is only data, else the command unchanged."""
    m = HEREDOC.search(cmd)
    if not m: return cmd
    head, tail, body, after = cmd[:m.start()], m[3], m[4] or "", cmd[m.end():]
    if any(not AFTER_OK.fullmatch(p) for p in SPLIT.split(after) if p.strip(" \t)\"")): return cmd
    line = head.rsplit("\n", 1)[-1]
    seg = re.split(r"&&|\|\||[;|&]", line)[-1].strip()
    if seg == "cat" or seg.startswith("cat "): ok = TO_DOC.fullmatch(seg[3:] + " " + tail) is not None      # written to a document
    elif tail.strip(): ok = False                                                                        # something else reads it on that line
    elif PY_STDIN.fullmatch(seg): ok = inert_python(body)
    elif seg.endswith("$(cat"): ok = TEXT_FLAG.match(seg[:-3]) is not None                               # `--body "$(cat <<'EOF'`
    else: ok = BODY_FILE.fullmatch(seg) is not None
    return head + tail + after if ok else cmd

def base(t): return re.sub(r"\.exe$", "", t.replace("\\", "/").rsplit("/", 1)[-1]).lower()

def known(t):
    b = base(t)
    return b in WRAPPERS or b in SHELLS or b in ("git", "gh", "eval", "curl", "wget", "export", "unset") or bool(INTERP.fullmatch(b))

def check_inline(text):
    """An inline script (python -c, node -e, a heredoc) that names a refused step."""
    for rx, why in INLINE_BAD:
        if rx.search(text): return why
    if MERGE_API.search(text) and re.search(r"api\.github\.com|graphql|\bgh\b", text): return "merge via the API"
    return ""

def check_tok(tok, full, branch, depth):
    while tok and ASSIGN.fullmatch(tok[0]):
        if OWN_SETTINGS.match(tok[0]): return "changing the guard's own settings"
        tok = tok[1:]
    if not tok: return ""
    exe = base(tok[0])
    if exe in ("export", "unset", "declare", "typeset", "readonly") or exe in WRAPPERS:
        if any(OWN_SETTINGS.match(t) for t in tok[1:]): return "changing the guard's own settings"
    if exe in WRAPPERS:
        for j in range(1, len(tok)):
            if known(tok[j]):
                r = check_tok(tok[j:], " ".join(tok[j:]), branch, depth + 1)
                if r: return r
        return ""
    if any(re.search(PROT, t) for t in tok[1:]):
        sub = git_args(tok[1:])[0] if exe == "git" else ""
        if exe in MUTATORS or sub in ("rm", "mv") or (exe in ("sed", "perl", "ruby") and any(re.fullmatch(r"-[a-zA-Z]*i\S*|--in-place\S*", t) for t in tok[1:])):
            return "changing the guard, its settings, the hooks or the lane A mark"
    if exe == "eval": return check(" ".join(tok[1:]), branch, depth + 1)
    if exe == "git": return check_git(tok[1:], branch)
    if exe == "gh": return check_gh(tok)
    if exe in SHELLS:
        for i, t in enumerate(tok[1:], 1):
            if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*|-command", t, re.I) and i + 1 < len(tok): return check(" ".join(tok[i + 1:]), branch, depth + 1)
        if len(tok) > 2: return check(" ".join(tok[2:]), branch, depth + 1)
    elif INTERP.fullmatch(exe):
        if "<<" in full or any(re.fullmatch(r"-[a-zA-Z]*[ceEp]|--eval|-", t) for t in tok[1:]): return check_inline(full)
    elif exe in ("curl", "wget"):
        line = " ".join(tok)
        if MERGE_API.search(line) and re.search(r"api\.github\.com|graphql", line): return "merge via the API"
    return ""

def check(cmd, branch=current_branch, depth=0):
    if depth > 4: return "commands nested too deep for the guard to read"
    cmd = drop_data_heredoc(cmd)
    expanded = re.sub(r"\$\(|<\(|>\(|[()`]", ";", cmd)          # a `$(...)`, a subshell, a process substitution, backticks: their inside is a command too
    for text in dict.fromkeys((cmd, expanded)):
        for part in SPLIT.split(text):
            if TAMPER_REDIR.search(part): return "writing into the guard, its settings, the hooks or the lane A mark"
        for tok in segments(text):
            r = check_tok(tok, text, branch, depth)
            if r: return r
    return ""

# ---------- #1860 lane A ----------
MARKS = Path(os.environ.get("LANE_A_MARKS") or Path(tempfile.gettempdir()) / "claude-lane-a")

def _owner_order():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "runner"))
    import owner_order
    return owner_order

def _mark(session):
    return MARKS / re.sub(r"[^A-Za-z0-9_.-]", "_", str(session or "none"))

AUTO_HEAD = re.compile(r"^(?:[A-Z][A-Z0-9 #:()_/-]{5,}|[\[<])")   # an automatic message: an alarm or report head (REPORT #n:), a `[for X] ...` alarm, a `<task-notification>` block; not typed by the owner here

def record_ask(d):
    """#3310 an owner message typed into the inspector session is recorded in the ask ledger by code (Slack messages are recorded by the bridge). Never blocks, never raises."""
    try:
        p = d.get("prompt") or ""
        if not p.strip() or AUTO_HEAD.match(p.strip()) or "SLACK-OWNER-TEXT" in p[:200]: return
        sys.path.insert(0, str(Path(__file__).resolve().parent)); import ask_gate
        if ask_gate.role_of(d) != "inspector": return
        sys.path.insert(0, str(ask_gate.RUNNER)); import ask_ledger; ask_ledger.add(p)
    except Exception: pass

def _own(session):
    """(repo, issue) kept with the mark; None when the task named none."""
    try: repo, n = _mark(session).read_text(encoding="utf-8").split(); return (repo, int(n)) if "/" in repo else None
    except (OSError, ValueError): return None

def lane_a(d):
    """None = not a lane A event. Otherwise the reason to block ('' = allowed). A UserPromptSubmit with the mark sets the session mark."""
    ev, session = d.get("hook_event_name") or "", d.get("session_id") or ""
    if ev == "UserPromptSubmit":
        record_ask(d)
        try: oo = _owner_order()
        except Exception: return None
        if oo.is_lane_a_task(d.get("prompt") or ""):
            own = oo.own_order(d.get("prompt") or "")
            try: MARKS.mkdir(parents=True, exist_ok=True); _mark(session).write_text(f"{own[0]} {own[1]}" if own else "lane A", encoding="utf-8")
            except OSError: pass
        return None
    if not session or not _mark(session).exists(): return None
    try: oo = _owner_order()
    except Exception: return "lane A, and the read-only check could not load"   # fail closed
    tool = d.get("tool_name") or ""
    own = _own(session)
    if not oo.hook_refuses(tool, d.get("tool_input") or {}, own): return ""
    return f"{tool} writes, and an owner order in lane A is read-only. Only read, and report with `{oo.rest_comment(own)}`"

# ---------- #5345: the inspector stays free to talk ----------
QUICK_MS = 15000          # the longest a foreground command of the inspector may wait
FILING = re.compile(r"\bfile\.py['\"]?\s+(?:issue|pr|question)\b|\bgh\s+(?:issue|pr)\s+create\b")

def inspector_slow(d):
    """The reason to send this inspector call to the background ('' = let it run). Not a final refusal. Inside a sub-agent (agent_id) and for every other role nothing is held; errors fail open."""
    if d.get("hook_event_name") != "PreToolUse" or d.get("agent_id"): return ""
    tool, inp = d.get("tool_name") or "", d.get("tool_input") or {}
    if inp.get("run_in_background") is True: return ""
    if tool in ("Agent", "Task"): why = "a sub-agent in the foreground holds the chat"
    elif tool not in ("Bash", "PowerShell"): return ""
    elif FILING.search(inp.get("command") or ""): why = "filing is slow (a timeout would leave it half done)"
    elif not isinstance(inp.get("timeout"), (int, float)) or inp["timeout"] > QUICK_MS:
        why = f"a foreground command may wait {QUICK_MS // 1000} s at most (a short look-up: add timeout={QUICK_MS})"
    else: return ""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent)); import ask_gate
        if ask_gate.role_of(d) != "inspector": return ""
    except Exception: return ""
    return why

FINAL = ("This block is final (#4493): do not look for another way (a wrapper, alias, variable, script, other flag or tool). "
         "Stop this step, post `RESULT: STUCK <why>` (or a `QUESTION:`) on the issue and carry on with other work.")

def main():
    try: d = json.load(sys.stdin)
    except ValueError: return 0
    why = lane_a(d)
    if why:
        print(f"BLOCKED by the guard (#1860): {why}. {FINAL}", file=sys.stderr)
        return 2
    cmd = (d.get("tool_input") or {}).get("command") or ""
    why = check(cmd)
    if why:
        print(f"BLOCKED by the guard (#800): {why}. Ask the orchestrator/owner instead (FLOW.md: never merge, never force, never push to main). {FINAL}", file=sys.stderr)
        return 2
    why = inspector_slow(d)
    if why:
        print(f"HELD so the inspector stays free to talk (#5345): {why}. Not a refusal: make the same call with run_in_background: true "
              "(or give the work to a background sub-agent), say so in one line and keep answering.", file=sys.stderr)
        return 2
    return 0

if __name__ == "__main__": sys.exit(main())
