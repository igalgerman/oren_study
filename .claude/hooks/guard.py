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
#5345: the inspector's main session may not wait on slow work: filing (#5729: not `file.py issue|pr` while the write queue is drained) and sub-agents run in the background, any other foreground command for 15 s at most, and (#5398) LOOKUPS gh / owner_q.py look-ups per message to it."""
import ast, functools, json, os, re, shlex, subprocess, sys, tempfile
from pathlib import Path

PROTECTED = ("main", "master")
SPLIT = re.compile(r"\|\||&&|[;|&\n]")
MERGE_API = re.compile(r"(/merge\b|auto_merge|mergePullRequest|enablePullRequestAutoMerge|merge_pull_request)", re.I)

# ---------- #5888: separators inside closed quotes belong to the script, not to the shell ----------
QUOTED = re.compile(r"""\\[^\r\n]|'[^']*'|"(?:\\.|[^"\\])*"|(\|\||&&|[;|&\n])""", re.S)

def quoted_parts(cmd):
    """`cmd` cut only at the separators outside closed quotes. Judged next to the plain cut, never in its place."""
    out, i = [], 0
    for m in QUOTED.finditer(cmd):
        if m[1]: out.append(cmd[i:m.start()]); i = m.end()
    return out + [cmd[i:]]

def segments(cmd):
    for part in dict.fromkeys(SPLIT.split(cmd) + quoted_parts(cmd)):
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
    if pos[:1] == ["api"] and not draft_body_file(tok) and any(MERGE_API.search(c) for c in api_files(tok)): return "merge via the API (in a file)"
    return ""

def draft_body_file(tok):
    """The one typed file in this exact draft-create request is PR text."""
    if len(tok) != 15 or tok[:2] != ["gh", "api"]:
        return False
    # The method pair may stand before or after the path.
    if tok[2] in ("-X", "--method"):
        method, path = tok[2:4], tok[4]
    else:
        path, method = tok[2], tok[3:5]
    if method not in (["-X", "POST"], ["--method", "POST"]):
        return False
    if not re.fullmatch(r"repos/[\w-][\w.-]*/[\w-][\w.-]*/pulls", path):
        return False
    expected = {
        ("-f", "title"): r"[^\r\n]+",
        ("-f", "head"): r"(?:lane|claude)/[\w.-]+",
        ("-f", "base"): r"(?:main|master)",
        ("-F", "draft"): r"true",
        ("-F", "body"): r"@(?:[A-Za-z]:)?/?[\w.-]+(?:/[\w.-]+)*\.md",
    }
    for flag, field in zip(tok[5::2], tok[6::2]):
        key, _, value = field.partition("=")
        pattern = expected.pop((flag, key), None)
        if not pattern or not re.fullmatch(pattern, value):
            return False
    return not expected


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
WRITES = r"(?<!stdout)\.write|write_text|write_bytes|writeFile|appendFile|unlink|\.remove\b|\bremove\s*[(;]|\brename|os\.replace|rmtree|rmSync|truncate|,\s*['\"][rwax]?b?[wax+]b?\+?['\"]"          # #5449: how an inline script writes or deletes a file
INLINE_BAD = [(re.compile(r"\bpr(?!(?<=\{pr)\}[ \t]*[(;]merge-OK[);])\W+merge\b"), "gh pr merge"),   # #5135: `{pr} (merge-OK)` is the owner gate's message
              (re.compile(r"\bpush\b[^\n]{0,80}?(?<![\w/.-])(?:main|master)\b"), "push to the protected branch"),
              (re.compile(r"\bpush\b[^\n]{0,80}?(?:--force|--mirror|\s-f\b)"), "forced or mass push"),
              # #5449: the same steps the guard refuses as typed, inside an inline script
              (re.compile(r"\bpush\b[^\n]{0,80}?\bheads/(?:main|master)(?![\w/.-])"), "push to the protected branch"),
              (re.compile(r"\bgit\b[^\n]{0,60}?\bpush\b[^\n]{0,80}?(?:--no-verify|[\s'\"]\+\w)"), "push without its hooks (--no-verify) or forced (+refspec)"),
              (re.compile(r"core\.hookspath(?!\W{1,5}\.?githooks\b)", re.I), "changing the git hooks path (the pre-push hook is a guard)"),
              (re.compile(r"\bgit\b[^\n]{0,60}?\bpush\b[^\n\]]{0,80}?['\"]-f\b"), "forced or mass push"),
              (re.compile(rf"^(?=.*(?:\.claude/(?:hooks|settings)|\.githooks/|claude-lane-a)).*(?:{WRITES}|\bcopy|\bmove\b|symlink|chmod|\b(?:rm|mv|cp|tee|ln|dd|install|shred|rsync|patch|chown|rmdir|sed -i)\s)", re.M),
               "changing the settings, the hooks or the lane A mark"),
              (re.compile(rf"(?s)^(?=.*(?:\.claude/settings|claude-lane-a)).*(?:{WRITES})"), "changing the settings or the lane A mark")]          # the name may stand on another line, in a variable
SHELL_WORDS = {"if", "then", "elif", "else", "while", "until", "do", "!", "{", "coproc"}          # #5449: the command stands after them

# ---------- #5449: text that is only data (#5076, #5311) and a plain lane push (#5118, #5175) ----------
# Both exceptions need text that is plain from its first character: words, closed quotes with no expansion, simple separators. A comment, an open quote, `$`, a backtick,
# a backslash, a bracket, a redirect or `&` = not plain, and then the guard reads everything, as before.
WORD = r"""(?:[\w./:=@%+,~-]|'[^'\n]*'|"[^"$`\\\n]*")+"""
PLAIN = re.compile(rf"[ \t]*(?:{WORD}(?:[ \t]+{WORD})*[ \t]*)?")
SEP = re.compile(r"&&|\|\||[;|\n]")
LANE_PUSH = re.compile(r"git push(?: -u| --set-upstream)? origin (?:HEAD:(?:refs/heads/)?)?(?:lane|claude)/[\w./-]+")

def squeeze(c): return re.sub(r"[ \t]+", " ", c).strip()

def plain_commands(text):
    """-> ([(command, the separator after it)], the rest that is not plain)."""
    out, i = [], 0
    while i < len(text):
        c = PLAIN.match(text, i); s = SEP.match(text, c.end())
        if not s and c.end() < len(text): break
        out.append((c[0], s[0] if s else "")); i = s.end() if s else len(text)
    return out, text[i:]

def drop_lane_push(cmd):
    """A written-out push of a lane/ or claude/ branch is allowed whatever follows it: replaced by `true`, so its word `push` is not read together with a later command."""
    cmds, rest = plain_commands(cmd)
    return "".join((" true " if LANE_PUSH.fullmatch(squeeze(c)) else c) + s for c, s in cmds) + rest

PS_QUOTING = re.compile(r"[\u2018-\u201e]|--%")          # PowerShell only: a curly quote closes a straight one, and `--%` stops the reading of quotes
DATA_HEREDOC = re.compile(r"<<[ \t]*(['\"])(\w{1,40})\1([^\n]{0,500})\n")
# What may stand before the heredoc: an allow list of written-out commands, nothing that can run the text later, write a file or change what `cat` is. So no other script (tools/runner/quiet.py
# runs its arguments), no `git diff/log/show` (--output writes any file), no `git checkout/switch` or `gh` (they can bring in another name_guard.py), no fetch, no long git option.
QUIET = re.compile(r"(?:echo|mkdir|ls)(?: .*)?|cd (?:~?/)?\w[\w.-]*(?:/\w[\w.-]*)*/?")
GIT_ARGS = rf"(?: (?:-[Aamqs]+|(?!['\"]*-){WORD}))*"
BEFORE_OK = re.compile(QUIET.pattern + r"|python3? tools/name_guard\.py(?: origin/main\.\.HEAD)?|git (?:add|commit|status)" + GIT_ARGS + "|" + LANE_PUSH.pattern)
AFTER_OK = re.compile(r"git (?:add|status)" + GIT_ARGS)
REDIRECT = re.compile(r"(?<=\bcat)[ \t]*>>?[ \t]*[\w./-]+[ \t]*$")                             # `cat > x.md <<'EOF'`
TO_DOC = re.compile(r"[ \t]*>>?[ \t]*[\w./-]+\.(?:md|txt)[ \t]*")                            # a document: nothing here runs it
GH_TEXT = r"gh (?:pr|issue) (?:create|comment|edit)\b"
TEXT_FLAG = re.compile(rf"(?:{GH_TEXT}.* (?:--body|--title)|git commit\b.* (?:-m|--message))")
BODY_FILE = re.compile(rf"{GH_TEXT}.* (?:--body-file|-F) -")
PY_STDIN = re.compile(r"python[\d.]*(?: -)?")
PY_NODES = ("Module Import ImportFrom alias Expr Assign AugAssign Name Load Store Constant Attribute Call keyword JoinedStr FormattedValue BinOp Add If IfExp For Assert Compare "
            "Eq NotEq In NotIn Lt Gt LtE GtE BoolOp And Or UnaryOp Not USub Tuple List Dict Subscript Slice With withitem FunctionDef arguments arg Global Return").split()
PY_CALLS = {"Path", "open", "print", "len", "str"}
PY_ATTRS = {"Path", "read_text", "write_text", "read", "write", "replace", "sub", "search", "split", "splitlines", "join", "strip", "count", "startswith", "endswith", "append", "loads", "dumps"}
PY_KEYS = {"encoding", "newline", "count", "indent", "ensure_ascii"}
PY_PATH = re.compile(r"(?:tools|docs|oren2)(?:/[\w-][\w.-]*)+|[\w-][\w.-]*\.(?:md|txt)|(?!.*(?:\.\./|\.claude/|\.githooks|claude-lane-a))(?:/tmp|(?:[A-Za-z]:)?(?:/[\w.~-]+)*/scratchpad)(?:/[\w-][\w.-]*)*/(?:[\w-][\w.-]*\.(?:md|txt)|test_\w+\.py)")          # no part starts with a dot (.git, .claude, .githooks)

def safe_path(node):
    """#5449/#5633: a file name written out, in a source folder of the repo or a document at its root. An allow list: python loads files of the current folder by itself, and not only its own
    modules (Ubuntu's error hook imports apport.py when a script fails)."""
    return isinstance(node, ast.Constant) and isinstance(node.value, str) and bool(PY_PATH.fullmatch(node.value))

def script_names(tree):
    """#5633 -> (the names that only ever hold a safe written-out path, the script's own functions), or None when a name or a function could be swapped."""
    import builtins
    reserved = PY_CALLS | {"re", "json", "pathlib"}
    defs = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    if any(n not in tree.body or n.decorator_list for n in defs): return None
    funcs = {n.name for n in defs}
    if any(hasattr(builtins, x) for x in funcs): return None                                  # a call made before the def would run the built-in
    params = {n.arg for n in ast.walk(tree) if isinstance(n, ast.arg)}
    if any(x.startswith("__") or x in reserved for x in funcs | params): return None
    if funcs & params: return None                                                           # such a call runs whatever is passed in, or the default
    by_path = {id(n.targets[0]) for n in ast.walk(tree) if isinstance(n, ast.Assign) and len(n.targets) == 1 and safe_path(n.value)}
    good, bad = set(), funcs | params
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            if n.id in funcs: return None
            (good if id(n) in by_path else bad).add(n.id)
    return good - bad, funcs

def only_edits_files(src):
    """A python script made only of the known pieces above, which can do no more than read and write files whose names are written out in it."""
    if re.search(r"[\r\0]|^[ \t\f]*#.*coding[:=]", src, re.M): return False                      # python could read another text than the one checked here
    try: tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError, MemoryError): return False
    top = 0
    while top < len(tree.body) and isinstance(tree.body[top], (ast.Import, ast.ImportFrom)): top += 1
    if any(isinstance(n, (ast.Import, ast.ImportFrom)) for x in tree.body[top:] for n in ast.walk(x)): return False   # an import after a write could run the written file
    names = script_names(tree)
    if names is None: return False
    paths, funcs = names
    called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    for n in ast.walk(tree):
        if type(n).__name__ not in PY_NODES: return False
        if isinstance(n, ast.Import) and any(a.name not in ("pathlib", "re", "json") or a.asname for a in n.names): return False
        if isinstance(n, ast.ImportFrom) and (n.module != "pathlib" or n.level or [(a.name, a.asname) for a in n.names] != [("Path", None)]): return False
        if isinstance(n, ast.Name) and (n.id.startswith("__") or (isinstance(n.ctx, ast.Store) and n.id in PY_CALLS | {"re", "json", "pathlib"})): return False
        if (isinstance(n, ast.Name) and n.id in PY_CALLS or isinstance(n, ast.Attribute) and n.attr == "Path") and id(n) not in called: return False   # only called: `Path.replace(a, b)` moves a file, `P = Path` hides it
        if isinstance(n, ast.Attribute) and (n.attr not in PY_ATTRS or not isinstance(n.ctx, ast.Load)): return False
        if isinstance(n, ast.keyword) and n.arg not in PY_KEYS: return False
        if isinstance(n, ast.Call):
            name = n.func.id if isinstance(n.func, ast.Name) else n.func.attr if isinstance(n.func, ast.Attribute) else ""
            if isinstance(n.func, ast.Name) and name not in PY_CALLS | funcs or not name: return False
            if name == "replace" and len(n.args) < 2: return False                                   # Path.replace(target) moves a file
            if name in ("Path", "open"):
                if not n.args or len(n.args) > (2 if name == "open" else 1): return False
                path, mode = n.args[0], n.args[1:]
                if not (safe_path(path) or isinstance(path, ast.Name) and path.id in paths): return False   # safe_path: python may import other files by itself
                if not all(isinstance(a, ast.Constant) and isinstance(a.value, str) for a in mode): return False
    return True

# ---------- #5370: what may follow a heredoc that is only data. Nothing here can run a shell on the text ----------
import io, tokenize          # used only in this part
TEST_FILE = re.compile(r"[ \t]*>>?[ \t]*tools/(?:runner/)?test_\w+\.py[ \t]*")
# a gh call that only posts text: `pr create` names its branch, so gh pushes nothing itself
GH_POST = re.compile(rf"gh (?:(?:pr|issue) (?:comment|edit)|issue create|pr create(?= .*--head[ =])|api(?: (?:-X|--method) POST)? /?repos/[\w.-]+/[\w.-]+/(?:pulls|issues(?:/\d+/comments)?))(?: {WORD})*")
RUN_PY = re.compile(r"python3? (?:-B )?(?:tools|oren2)(?:/[\w-][\w.-]*)+\.py(?: --?[\w-]+(?:=[\w./-]+)?| \d+)*")          # no other words: a script may run its arguments (tools/runner/quiet.py)
SHOWN = re.compile(r"(?<![ \t])(?:(?:[ \t]+2>&1)?[ \t]*\|[ \t]*(?:tail|head)(?:[ \t]+-(?:n[ \t]*)?\d+)?|[ \t]+2>&1)[ \t]*(?=\Z|&&|\|\||[;\n])")          # `2>&1 | tail -3` only shortens what is shown

def python_text(src):
    """#5397: the text of a python file without what python never runs as a command: its comments, and a protected name that is only a keyword argument. Not valid python = unchanged."""
    if re.search(r"[\r\f\0]|coding[:=]", src): return src
    try: ast.parse(src); toks = list(tokenize.generate_tokens(io.StringIO(src).readline))
    except (SyntaxError, ValueError, RecursionError, MemoryError, tokenize.TokenError): return src
    lines, cuts, depth = src.split("\n"), [], 0
    for t, after in zip(toks, toks[1:]):
        if t.type == tokenize.OP: depth += {"(": 1, ")": -1}.get(t.string, 0)
        if t.type == tokenize.COMMENT: cuts.append((t, ""))
        elif t.type == tokenize.NAME and depth and after.string == "=" and OWN_SETTINGS.fullmatch(t.string): cuts.append((t, "_"))
    for t, new in reversed(cuts):
        row, a, b = t.start[0] - 1, t.start[1], t.end[1]
        lines[row] = lines[row][:a] + new + lines[row][b:]
    return "\n".join(lines)

def written_text(src):
    """The strings of a script that only edits files, also those written as bytes: all that such a script can write. Strings on one line are read together, an f-string as it is typed."""
    def said(n):
        if not isinstance(n, ast.Constant): return ast.get_source_segment(src, n) or ""
        return n.value.decode("utf-8", "replace") if isinstance(n.value, bytes) else n.value
    tree = ast.parse(src)
    inside = {id(c) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for c in ast.walk(n) if c is not n}
    strings = [n for n in ast.walk(tree) if id(n) not in inside and (isinstance(n, ast.JoinedStr) or isinstance(n, ast.Constant) and isinstance(n.value, (str, bytes)))]
    out, end = "", 0
    for n in sorted(strings, key=lambda n: (n.lineno, n.col_offset)):
        out += (" " if n.lineno == end else "\n") + said(n)
        end = n.end_lineno
    return out

def harmless_after(follow, moved, text):
    """May these commands follow a heredoc that is only data? When one of them runs a python file, what was written (`text`) is judged like an inline script and like commands."""
    then, rest = plain_commands(SHOWN.sub("", follow))
    if rest or any(s == "|" for _, s in then): return False
    left = [c for c in (squeeze(c) for c, _ in then) if c and not GH_POST.fullmatch(c) and (moved or not AFTER_OK.fullmatch(c))]
    if not all(RUN_PY.fullmatch(c) for c in left): return False
    return not left or not (check_inline(text) or check(text, lambda: "main", 1))

def file_text_hint(cmd):
    """#5499: a refusal that comes only from the text `cat` writes into a source file, which nothing in the command runs, says so. Never raises: an error here must not let the command run."""
    try:
        m = DATA_HEREDOC.search(cmd); lines = cmd[m.end():].split("\n") if m else []
        if not m or m[2] not in lines: return ""
        head, after = cmd[:m.start()], "\n".join([""] + lines[lines.index(m[2]) + 1:])
        to = REDIRECT.search(head) or re.search(r"\bcat[ \t]*$", head) and re.fullmatch(r"[ \t]*>>?[ \t]*[\w./-]+[ \t]*", m[3])
        name = to[0].strip("> \t") if to else ""
        if not re.fullmatch(r"(?:tools|docs|oren2)(?:/[\w-][\w.-]*)+(?<!\.sh)", name) or not harmless_after(after, False, "") or any(RUN_PY.fullmatch(squeeze(c)) for c in SEP.split(SHOWN.sub("", after))): return ""
        return "" if check(head + m[3] + after) else f" The guard read this in the text that the command writes into {name}: use the Write tool for that file (the one exception to 'do not look for another way' below), or drop the step."
    except Exception: return ""

HTML_DOCUMENT = re.compile(r"[ \t]*>>?[ \t]*(/(?:(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*)/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*\.html)[ \t]*")


def outside_html_document(redirect):
    """#5787: accept a single literal absolute HTML destination outside the checkout."""
    match = HTML_DOCUMENT.fullmatch(redirect)
    if not match:
        return False
    try:
        path = Path(os.path.abspath(match[1]))
        resolved = path.resolve()
        root = Path(__file__).resolve().parents[2]
        if resolved != path or root == resolved or root in resolved.parents:
            return False
        # Existing aliases and non-regular files are outside this exception.
        if path.exists():
            return path.is_file() and path.stat().st_nlink == 1
        return True
    except (OSError, RuntimeError, ValueError):
        return False


def drop_data_heredoc(cmd):
    """-> the command without the body of its heredoc when that body is only data, else the command unchanged."""
    m = DATA_HEREDOC.search(cmd)
    if not m: return cmd
    lines, end = cmd[m.end():].split("\n"), m[2]
    if end not in lines: return cmd
    body, after = lines[:lines.index(end)], "\n".join([""] + lines[lines.index(end) + 1:])
    if any(x.strip().startswith(end) for x in body): return cmd   # `EOF)` can end it early in bash
    head, tail, follow = cmd[:m.start()], m[3], after
    if PS_QUOTING.search(head): return cmd                                                             # in PowerShell the marker can then be text, and the lines after it are commands
    text = re.search(r' "\$\(cat[ \t]*$', head)                                                      # `--body "$(cat <<'EOF'` ... `)"`
    redirect = None if text else REDIRECT.search(head)
    before, rest = plain_commands(head[:text.start()] if text else head[:redirect.start()] if redirect else head)
    if rest or not before or before[-1][1]: return cmd                                                 # not plain up to the marker
    moved = any(squeeze(c).startswith("cd ") for c, _ in before[:-1])                                  # in another folder tools/name_guard.py and the git hooks are other programs
    if any(s == "|" or (squeeze(c) and not (QUIET if moved else BEFORE_OK).fullmatch(squeeze(c))) for c, s in before[:-1]): return cmd
    last = squeeze(before[-1][0])
    if text:
        ok = not tail.strip() and TEXT_FLAG.fullmatch(last) and re.match(r"\n[ \t]*\)\"(?=[ \t\n;&]|$)", after)
        follow = re.sub(r"^[ \t]*(?:" + WORD + r"[ \t]*)*", "", after[ok.end():]) if ok else ""        # more flags of the same command
    elif last == "cat":
        # #5874: nothing may be glued to the heredoc marker after a redirect.
        if redirect and tail.strip(" \t"):
            ok = False
        else:
            destination = redirect[0] if redirect else tail
            ok = TO_DOC.fullmatch(destination) or outside_html_document(destination)
    elif tail.strip(): ok = False                                                                    # something else reads it on that line
    elif PY_STDIN.fullmatch(last): ok = only_edits_files("\n".join(body))
    else: ok = BODY_FILE.fullmatch(last)
    src = "\n".join(body)
    if last == "cat" and TEST_FILE.fullmatch(redirect[0] if redirect else tail): src = python_text(src)
    if not ok or re.search(r"LANE_A_MARKS|CLAUDE_PROJECT_DIR", src): return cmd
    if not harmless_after(follow, moved, written_text(src) if PY_STDIN.fullmatch(last) else src): return cmd
    return cmd[:m.start()] + tail + after

# ---------- #5494: a command that continues on the next line ----------
CONTINUED = [re.compile(rf"(?<!{c})((?:{c}{c})*){c}\r?\n") for c in (r"\\", "`")]          # bash, PowerShell; an even number of them is the character itself, not a continuation

MANY = 100          # more continued lines than this are refused: joining them all would take too long, and a guard that is too slow does not guard

def joined(cmd):
    """-> the texts to judge next to `cmd` as written: its continued lines joined. One shell at a time: a backtick that ends a line in bash closes a substitution.
    A line with a `#` may be a comment, which does not continue: then what follows it is also judged as its own command."""
    out = []
    for rx in CONTINUED:
        if not rx.search(cmd): continue
        out.append(rx.sub(r"\1", cmd))
        for m in rx.finditer(cmd):
            if "#" in cmd[cmd.rfind("\n", 0, m.start()) + 1:m.start()]:
                run, i = "", m.end()
                while (n := rx.search(cmd, i)) and "\n" not in cmd[i:n.start()]: run += cmd[i:n.start()] + n[1]; i = n.end()
                out.append(run + cmd[i:].split("\n", 1)[0])
    return out

# ---------- #5449: a review that names the merge code, posted as a comment (#5314) ----------
# Read from the text as typed, not from split words (there an escaped quote looks like a real one). The target stands before any text of the comment, so nothing in that text can take its place (gh takes
# one target). The curly quotes are quotes in PowerShell.
GH_OPT = r"[ \t]+(?:(?:-X|--method)[ \t]+POST|-XPOST|--method=POST|--silent|(?:-q|--jq)[ \t]+(?:[\w.]+|'[\w.]+'))"
IN_1, IN_2 = r"[^'\u2018-\u201b]*", r'[^"$`\\\u201c-\u201e]*'
BODY = rf"""[ \t]+(?:-f|-F|--field|--raw-field)[ \t]+(?:body=@?(?:[\w./:=%+~-]+|'{IN_1}'|"{IN_2}")|'body={IN_1}'|"body={IN_2}")"""
COMMENT_POST = re.compile(rf"[ \t]*(?:timeout[ \t]+[0-9]+[ \t]+)?gh[ \t]+api(?:{GH_OPT})*[ \t]+/?repos/(?:[\w.-]+|\{{owner\}})/(?:[\w.-]+|\{{repo\}})/issues/[0-9]+/comments(?:{GH_OPT}|{BODY})*"
                          r"(?:[ \t]+(?:2>&1|[12]?>[ \t]*/dev/null))*(?:[ \t]*\|[ \t]*(?:tail|head)(?:[ \t]+-(?:n[ \t]*)?[0-9]+)?)?[ \t]*(?=\Z|&&|\|\||[;\n])")

def drop_comment_post(cmd):
    """A `gh api` call that can only post a comment on an issue or PR is replaced by `true`: what the comment says, or the file it comes from, is text. gh prints the comment again, so its output may only
    be shown or dropped. Only when the WHOLE line is such calls and BEFORE_OK commands: a loop or group could run the output, `$_` after it is the comment text, PowerShell goes on with a line that starts
    with `|`, and a curly quote or `--%` changes there what is quoted."""
    out, i, s = "", 0, True
    while s:
        post = COMMENT_POST.match(cmd, i); c = post or PLAIN.match(cmd, i); s = SEP.match(cmd, c.end())
        if not post and (s and s[0] == "|" or not s and c.end() < len(cmd) or PS_QUOTING.search(c[0]) or squeeze(c[0]) and not BEFORE_OK.fullmatch(squeeze(c[0]))): return cmd
        out += (" true " if post else c[0]) + (s[0] if s else ""); i = s.end() if s else len(cmd)
    return out

def base(t): return re.sub(r"\.exe$", "", t.replace("\\", "/").rsplit("/", 1)[-1]).lower()

def known(t):
    b = base(t)
    return b in WRAPPERS or b in SHELLS or b in ("git", "gh", "eval", "curl", "wget", "export", "unset") or bool(INTERP.fullmatch(b))

def runs_inline(args, text):
    """Does an interpreter with these arguments take its script from the command itself?"""
    return "<<" in text or any(re.fullmatch(r"-[a-zA-Z]*[ceEp]|--eval|-", t) for t in args)

@functools.lru_cache(maxsize=32)          # #5888: one long command is read once, however many wrappers it holds
def check_inline(text):
    """An inline script (python -c, node -e, a heredoc) that names a refused step."""
    for rx, why in INLINE_BAD:
        if rx.search(text): return why
    if MERGE_API.search(text) and re.search(r"api\.github\.com|graphql|\bgh\b", text): return "merge via the API"
    return ""

def check_tok(tok, full, branch, depth):
    while tok and (tok[0] in SHELL_WORDS or ASSIGN.fullmatch(tok[0])):
        if OWN_SETTINGS.match(tok[0]): return "changing the guard's own settings"
        tok = tok[1:]
    if not tok: return ""
    exe = base(tok[0])
    if exe in ("export", "unset", "declare", "typeset", "readonly") or exe in WRAPPERS:
        if any(OWN_SETTINGS.match(t) for t in tok[1:]): return "changing the guard's own settings"
    if exe in WRAPPERS:
        k = next((j for j in range(1, len(tok)) if INTERP.fullmatch(base(tok[j]))), 0)          # #5888: the piece is cut at the first separator, so judge the whole text too
        if k and runs_inline(tok[k + 1:], full):
            r = check_inline(full)
            if r: return r
        first = {base(t): j for j, t in reversed(list(enumerate(tok)))}
        for j in range(1, len(tok)):
            if known(tok[j]) and base(tok[j]) not in WRAPPERS or base(tok[j]) in MUTATORS | {"sed"} and first[base(tok[j])] == j:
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
        if runs_inline(tok[1:], full): return check_inline(full)
    elif exe in ("curl", "wget"):
        line = " ".join(tok)
        if MERGE_API.search(line) and re.search(r"api\.github\.com|graphql", line): return "merge via the API"
    return ""

def check(cmd, branch=current_branch, depth=0):
    if depth > 4: return "commands nested too deep for the guard to read"
    if not depth: cmd = drop_lane_push(drop_comment_post(drop_data_heredoc(cmd)))          # #5449: only on the command as it was typed
    if any(len(rx.findall(cmd)) > MANY for rx in CONTINUED): return "too many continued lines for the guard to read"
    texts = [cmd] + [drop_lane_push(t if depth else drop_comment_post(t)) for t in joined(cmd)]          # #5494
    expanded = [re.sub(r"\$\(|<\(|>\(|[()`]", ";", t) for t in texts]          # a `$(...)`, a subshell, a process substitution, backticks: their inside is a command too
    for text in dict.fromkeys(texts + expanded):
        for part in SPLIT.split(text):
            if TAMPER_REDIR.search(part): return "writing into the guard, its settings, the hooks or the lane A mark"
        for tok in segments(text):
            r = check_tok(tok, text, branch, depth)
            if r: return r
    return ""

# ---------- #5623: a python test file written by `cat` is data too: only `git add/status` may follow it, so nothing in the same command runs it ----------
TO_DOC = re.compile(TO_DOC.pattern + r"|[ \t]*>>?[ \t]*tools/(?:runner/)?test_\w+\.py[ \t]*")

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
QUEUED = re.compile(r"file\.py['\"]?\s+(?:issue|pr)")        # #5729: the filings the write queue takes

LOOKUPS = 2               # #5398: gh / owner_q.py look-ups the inspector's main session makes itself per message to it (docs/agents/free-to-talk.md)
TELLS = ("ask", "replace", "answered")          # owner_q.py: asking the owner and recording his answer are never held

HEREDOC = re.compile(r"(?<!<)<<(?!<)-?[ \t]*\\?(['\"]?)([A-Za-z_]\w*)\1")

def _no_heredocs(cmd):
    """The command without heredoc bodies (they are text, not commands). A heredoc with no end line is left as it is."""
    lines, out, i = cmd.split("\n"), [], 0
    while i < len(lines):
        out.append(lines[i])
        for m in HEREDOC.finditer(lines[i]):
            end = next((j for j in range(i + 1, len(lines)) if lines[j].strip() == m.group(2)), None)
            if end is None: break
            i = end
        i += 1
    return "\n".join(out)

def _scan(cmd):
    """-> (the command with its shell comments cut, the `$(...)` / backtick bodies found inside double quotes; unquoted ones are seen as words anyway)."""
    out, subs, q, i, n = [], [], "", 0, len(cmd)
    while i < n:
        c, j = cmd[i], i + 1
        if c == "\\" and q != "'": j = i + 2
        elif q == '"' and cmd.startswith("$(", i):
            depth, j = 1, i + 2
            while j < n and depth: depth += {"(": 1, ")": -1}.get(cmd[j], 0); j += 1
            subs.append(cmd[i + 2:j - 1])
        elif q == '"' and c == "`" and cmd.find("`", j) > 0:
            j = cmd.find("`", j) + 1; subs.append(cmd[i + 1:j - 1])
        elif c == q: q = ""
        elif not q and c in "'\"": q = c
        elif not q and c == "#" and (not i or cmd[i - 1] in " \t\n;|&("):
            end = cmd.find("\n", i); i = n if end < 0 else end
            continue
        out.append(cmd[i:j]); i = j
    return "".join(out), subs

def _reply(rest):
    """`gh ... comment` or a comment posted over `gh api`: the words after `gh`."""
    while rest and (rest[0] in ("-R", "--repo") or rest[0].startswith("--repo=")): rest = rest[1 if "=" in rest[0] else 2:]
    if rest[:1] in (["issue"], ["pr"]): return rest[1:2] == ["comment"]
    return rest[:1] == ["api"] and any(re.search(r"/comments(/\d+/replies)?$", a) for a in rest) and any("body=" in a for a in rest)

def _parts(text):
    """The command's words, one list per simple command (split at ; | & < > and parentheses outside quotes). ValueError when a quote is left open."""
    lex = shlex.shlex(text.replace("\n", " ; "), posix=True, punctuation_chars=True); lex.whitespace_split = True; lex.commenters = ""
    parts = [[]]
    for t in lex:
        if t and all(c in "();<>|&" for c in t): parts.append([])
        else: parts[-1].append(t)
    return parts

def _script(rest):
    """The words after a shell's name -> the script of its `-c`, or ''."""
    k = next((k for k, a in enumerate(rest) if re.fullmatch(r"-[a-z]*c", a)), None)
    return rest[k + 1] if k is not None and rest[k + 1:] else ""

def _lookups(cmd, depth=0):
    """How many gh / owner_q.py look-ups this command makes. A reply (a comment) and asking the owner are not look-ups; words inside quotes are not commands
    (but a `$(...)` in double quotes and a `bash -c` script are)."""
    if depth > 4: return 0
    text, subs = _scan(_no_heredocs(cmd))
    try: parts = _parts(text)
    except ValueError: parts = list(segments(text))
    n = sum(_lookups(s, depth + 1) for s in subs)
    for tok in parts:
        for i, t in enumerate(tok):
            b, rest = base(t), tok[i + 1:]
            if b == "gh": n += not _reply(rest)
            elif b == "owner_q.py": n += (rest[2:] if rest[:1] == ["--repo"] else rest)[:1] not in [[v] for v in TELLS]
            elif b in SHELLS: n += _lookups(_script(rest), depth + 1)
            elif ASSIGN.fullmatch(t) or b in WRAPPERS or INTERP.fullmatch(b) or re.fullmatch(r"-.*|\d+[smh]?|\$|then|do|if|elif|while|until|\{|!", t): continue
            break
    return n

def _role(d, ask_gate):
    """The session's role, remembered per session and transcript (reading a long transcript on every command is slow). An unknown role is not kept: a title may come later."""
    session, tp = d.get("session_id"), str(d.get("transcript_path") or "")
    f = MARKS / (_mark(session).name + ".role")
    try:
        role, path = f.read_text(encoding="utf-8").split("\n", 1)
        if session and path == tp: return role
    except (OSError, ValueError): pass
    role = ask_gate.role_of(d)
    if session and tp and role and role != "other":
        try: MARKS.mkdir(parents=True, exist_ok=True); f.write_text(f"{role}\n{tp}", encoding="utf-8")
        except OSError: pass
    return role

def _turn(session):
    return MARKS / (_mark(session).name + ".lookups")

def _posts_now(cmd, depth=0):
    """Does a command with a filing in it carry --wait or --owner-order (argparse takes a shortened flag too)? #5672: also inside a `$(...)` in double quotes
    and a `bash -c` script, each looked at only when it has a filing itself. Nested too deep = yes. ValueError when a quote is left open."""
    if not FILING.search(cmd): return False
    if depth > 4: return True
    text, subs = _scan(_no_heredocs(cmd))
    for tok in _parts(text):
        for i, t in enumerate(tok):
            if t.startswith(("--wa", "--owner")) or t.split("=")[0] in ("--o", "--ow", "--own", "--owne"): return True
            if base(t) in SHELLS: subs.append(_script(tok[i + 1:]))
    return any(_posts_now(s, depth + 1) for s in subs)

def _queued_filing(cmd):
    """#5729: True when every filing in the command is a `file.py issue|pr` that only queues (the watchdog drains, #5283) and so returns at once.
    Posting at once (--wait, --owner-order), `file.py question`, `gh ... create`, a stale queue or any error -> False."""
    if any(not QUEUED.fullmatch(m.group()) for m in FILING.finditer(cmd)): return False
    try:
        if _posts_now(cmd): return False
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "runner")); import jobq
        return jobq.alive()
    except Exception: return False

def inspector_slow(d):
    """The reason to send this inspector call to the background ('' = let it run). Not a final refusal. Inside a sub-agent (agent_id) and for every other role nothing is held; errors fail open."""
    if d.get("hook_event_name") == "UserPromptSubmit":          # #5398: a message to the session starts its count again
        try: _turn(d.get("session_id")).unlink()
        except OSError: pass
        return ""
    if d.get("hook_event_name") != "PreToolUse" or d.get("agent_id"): return ""
    tool, inp = d.get("tool_name") or "", d.get("tool_input") or {}
    n = 0
    if inp.get("run_in_background") is True: return ""
    if tool in ("Agent", "Task"): why = "a sub-agent in the foreground holds the chat"
    elif tool not in ("Bash", "PowerShell"): return ""
    elif FILING.search(inp.get("command") or "") and not _queued_filing(inp["command"]): why = "filing is slow (a timeout would leave it half done)"
    elif not isinstance(inp.get("timeout"), (int, float)) or inp["timeout"] > QUICK_MS:
        why = f"a foreground command may wait {QUICK_MS // 1000} s at most (a short look-up: add timeout={QUICK_MS})"
    else:
        why, n = "", _lookups(inp.get("command") or "")
        if not n: return ""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent)); import ask_gate
        if _role(d, ask_gate) != "inspector": return ""
        if n:
            f = _turn(d.get("session_id"))
            done = int(f.read_text(encoding="utf-8")) if f.exists() else 0
            if done >= LOOKUPS: return f"{done} gh / owner_q.py look-ups since the last message to you ({LOOKUPS} at most); a chain of short ones keeps the chat busy too"
            MARKS.mkdir(parents=True, exist_ok=True); f.write_text(str(done + n), encoding="utf-8")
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
    try: why = check(cmd)
    except Exception as e: why = f"the guard could not read this command ({type(e).__name__})"          # #5449: any other exit code than 2 would let it run
    if why:
        print(f"BLOCKED by the guard (#800): {why}.{file_text_hint(cmd)} Ask the orchestrator/owner instead (FLOW.md: never merge, never force, never push to main). {FINAL}", file=sys.stderr)
        return 2
    why = inspector_slow(d)
    if why:
        print(f"HELD so the inspector stays free to talk (#5345): {why}. Not a refusal: make the same call with run_in_background: true "
              "(or give the work to a background sub-agent), say so in one line and keep answering.", file=sys.stderr)
        return 2
    return 0

if __name__ == "__main__": sys.exit(main())
