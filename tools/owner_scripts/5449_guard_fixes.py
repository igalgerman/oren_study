#!/usr/bin/env python3
"""#5449 owner script (owner yes, 23 and 24 Dec; agents never run it: it changes the command guard): brings the guard fixes to GitHub as ONE PR.
It holds the fixes of PR 5400 (#5076, #5118, #5135, #5175, the guard part of #5311) without the holes its reviews found, and #5494 and #5633. #5397 is not in it.
What changes in .claude/hooks/guard.py (its test rows go into tools/runner/test_guard.py):
  Passes now:
  - a quoted heredoc that is only data (a .md/.txt file, the text of a PR, issue or commit, a python script that can only edit files it names) is not read as commands;
    #5633: such a script may keep a file name in a variable and have its own plain functions;
  - a plain push of a lane/ or claude/ branch, written out, no longer makes a LATER command of the same line look like a forced or protected push;
  - the owner gate message `{pr} (merge-OK)` is not a merge;
  - a `gh api` call that can only post a comment on an issue or PR (one written-out target, no field but the body, its output only shown or dropped, nothing but known harmless commands on the line) may name the merge code in its text or body file.
  The exceptions hold only for text the guard can read word by word from its start; on any doubt it reads everything, as today.
  Refused now, was missed: a command continued on the next line (#5494); a command after `if`, `then`, `do` and the like; the settings, hooks or lane A mark changed behind a wrapper or by an inline script;
  the hooks path, `--no-verify`, a `+` push or a push to refs/heads/main inside an inline script.
New: tools/runner/test_guard_dangerous.py, the list of commands that must stay refused. CI runs it, so every later guard change is held to it.
Wording: docs/agents/owner-only-areas.md and worker-sheet.md say when agents may change the guard (owner, 24 Dec: reviewed, that test green, Opus with effort high).
What it does NOT open: nothing in the guard is loosened for guard changes themselves. The guard never read the edit tool, and `git add`, commit and a lane push of the guard file are not refused.
It never touches your working copy: it takes the files from origin/main and works in a temporary git worktree on the branch owner/5449-guard-fixes-3, commits, pushes and opens the PR.
The guard changes only when you merge that PR.
Backup first: the files as they are on main, OUTSIDE the repo (your temp folder; the path is printed).
Changes NOTHING when: main already has the fixes, a file is not as expected, or that branch already exists.
Undo: before the merge, --undo deletes the branch this script made (that closes its PR), only if nobody added to it; after the merge, revert its commit.
Run from any folder: python3 tools/owner_scripts/5449_guard_fixes.py   (--check only prints what it would do; any other flag than --check and --undo stops with exit 2)"""
import argparse, subprocess, sys, tempfile
from pathlib import Path

GUARD, GUARD_TEST, DANGER_TEST = ".claude/hooks/guard.py", "tools/runner/test_guard.py", "tools/runner/test_guard_dangerous.py"
AREAS, SHEET = "docs/agents/owner-only-areas.md", "docs/agents/worker-sheet.md"
BRANCH = "owner/5449-guard-fixes-3"      # the earlier runs (24 Dec) left owner/5449-guard-fixes (PR 5671, closed) and owner/5449-guard-fixes-2 (PR 5850)
TITLE = "Command guard: false stops fixed, missed forms closed, dangerous-commands test, by the owner's script (#5449)"
BODY = ("Opened by the owner's run of `tools/owner_scripts/5449_guard_fixes.py` (#5449). It replaces PR 5400, 5671, 5588, 5639 and 5850.\n\n"
        "- Five false stops fixed, and an edit script that only quotes merge words passes (#5633).\n"
        "- A review that names the merge code can be posted as a comment with `gh api` (the stop that held PR 5846, #5314).\n"
        "- The hole found in PR 5850 is closed: a heredoc into a hook or script file no longer passes as a document (#5874).\n"
        "- Refused now, was missed: a continued line (#5494), a command after `then` or `do`, settings and hooks changed behind a wrapper or by an inline script (for the hooks: the name and the write on one line).\n"
        "- New `tools/runner/test_guard_dangerous.py`: the commands that must stay refused. Every later guard change is held to it.\n"
        "- Two instruction files say when agents may change the guard.\n\n"
        "Acceptance:\n"
        "1. The script (backup, `--check`, undo, nothing changed when not as expected, never auto-run): `tools/test_owner_script_5449.py`\n"
        "2. The two holes of the PR 5400 review are closed: `tools/runner/test_guard.py` (`BYPASS`)\n"
        "3. #5397 is not in it (moved out by the owner): `tools/owner_scripts/5449_guard_fixes.py` (its first lines say so)\n"
        "4. An independent Opus review passed the script, then one command: `tools/owner_scripts/registry.json` (id 5449, owner-only)\n"
        "5. No agent runs the script: `tools/test_owner_script_5449.py` (part j, owner-only)\n"
        "6. #5494, #5633 and the Path.replace hole, nothing wider: `tools/runner/test_guard.py` and `tools/runner/test_guard_dangerous.py`\n"
        "7. The list of dangerous commands, before and after the change: `tools/runner/test_guard_dangerous.py` (`ALWAYS`), `tools/test_owner_script_5449.py` (part i)\n"
        "8. A later guard change is a reviewed agent PR: `docs/agents/owner-only-areas.md`\n"
        "9. The instruction wording: `docs/agents/owner-only-areas.md` and `docs/agents/worker-sheet.md`\n\n"
        "LIVE-CHECK: grep -n PS_QUOTING.search(head) .claude/hooks/guard.py\n\n"
        "Undo: close this PR, or revert it after the merge.\n\n"
        "Fixes #5076\nFixes #5118\nFixes #5135\nFixes #5175\nRefs #5494\nFixes #5633\nRefs #5311\nRefs #5449")          # #5494 needs a live step first: the runner refuses `Fixes` for it (PR 5850)

# ---------- the new guard code ----------
BLOCK = r'''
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
PY_PATH = re.compile(r"(?:tools|docs|oren2)(?:/[\w-][\w.-]*)+|[\w-][\w.-]*\.(?:md|txt)")          # no part starts with a dot (.git, .claude, .githooks)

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

def drop_data_heredoc(cmd):
    """-> the command without the body of its heredoc when that body is only data, else the command unchanged."""
    m = DATA_HEREDOC.search(cmd)
    if not m: return cmd
    lines, end = cmd[m.end():].split("\n"), m[2]
    if end not in lines: return cmd
    body, after = lines[:lines.index(end)], "\n".join([""] + lines[lines.index(end) + 1:])
    if any(x.strip().startswith(end) or re.search(r"LANE_A_MARKS|CLAUDE_PROJECT_DIR", x) for x in body): return cmd   # `EOF)` can end it early in bash; #5397 is not decided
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
    elif last == "cat": ok = TO_DOC.fullmatch(redirect[0]) and not tail.strip(" \t") if redirect else TO_DOC.fullmatch(tail)   # #5874: `cat > run.sh<<'EOF'.md` writes run.sh
    elif tail.strip(): ok = False                                                                    # something else reads it on that line
    elif PY_STDIN.fullmatch(last): ok = not after.strip() and only_edits_files("\n".join(body))
    else: ok = BODY_FILE.fullmatch(last)
    then, rest = plain_commands(follow)
    if not ok or rest or any(s == "|" or (squeeze(c) and (moved or not AFTER_OK.fullmatch(squeeze(c)))) for c, s in then): return cmd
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

'''

# ---------- its test rows (they join the lists of test_guard.py) ----------
ROWS = r'''# ---------- #5449: false stops that pass now (#5076, #5118, #5135, #5175, #5311), and what stays refused next to them ----------
_PY, _PUSH, _INLINE, _TEXT = "python3 - <<'EOF'\n%s\nEOF", "git push -u origin lane/5118", "python3 -c 'print(1)' && ", "git push origin main"
_API = " && gh api -X POST repos/a/b/pulls -f title=x"
_EDIT = _PY % "from pathlib import Path\np = Path('tools/runner/test_x.py')\np.write_text(p.read_text().replace('a', 'gh pr merge 5'))"
OK_STILL += [
    # #5135: the text of the owner gate message
    _PY % "msg = f\"cannot read the owner gate of PR #{pr} (merge-OK)\"", "python3 -c 'print(f\"cannot read the owner gate of PR #{pr} (merge-OK)\")'",
    "python3 - <<'EOF'\nimport os\nm = f\"PR #{pr} (merge-OK)\"\nEOF",
    # #5076: a python step that writes docs; a commit + lane push + draft PR whose body is a heredoc; a doc written with cat; a body from stdin
    "cd /x && " + _PY % ("from pathlib import Path\nimport re\np = Path(\"docs/agents/codex.md\")\ns = p.read_text(encoding=\"utf-8\")\ns = re.sub(\"old\", \"new\", s)\n"
                         "p.write_text(s + \"A push to main is refused.\\nNever `gh pr merge`.\\n\", encoding=\"utf-8\")\n"
                         "Path(\"docs/agents/providers.md\").write_text(\"\"\"Before the push: merge main.\ngit push origin main is blocked.\n\"\"\")"),
    "git commit -m x && python3 tools/name_guard.py origin/main..HEAD && git push -u origin claude/x && gh pr create --draft --base main --head claude/x --title t "
    "--body \"$(cat <<'EOF'\nBefore the push: merge main. Never `gh pr merge`.\nEOF\n)\"",
    "python3 tools/name_guard.py && cat > docs/notes.md <<'EOF'\nbefore the push: merge main\n`gh pr merge` is refused\nEOF\ngit add docs/notes.md",
    "cat <<'EOF' >> docs/notes.md\ngit push origin main\nEOF", "gh pr create --head claude/x --body-file - <<'EOF'\nrun python3 before the push to main\nEOF",
    "git commit -m \"$(cat <<'EOF'\nguard: gh pr merge stays refused\n\ngit push origin main too\nEOF\n)\"",
    # #5311: an edit of a test file whose text names the merge command
    _EDIT,
    # #5118 / #5175: a later command's -f or `main` is not the push's
    _INLINE + _PUSH + _API, _PUSH + _API + " && python3 -c 'print(1)'", _INLINE + _PUSH + " && git fetch origin main", _INLINE + _PUSH + "; git log main..HEAD",
    _INLINE + _PUSH + "; gh pr create --base main --head lane/5118 --title t --body b", _INLINE + "git push origin HEAD:claude/x\ngh api repos/a/b/pulls -f base=main",
]
_FORCED = ["git push --force origin lane/1", "git push -f origin lane/1", "git push origin lane/1 -f", "git push -uf origin lane/1", "git push --force-with-lease origin lane/1",
           "git push origin +lane/1", "git push --all origin", "git push --mirror", "git push --prune origin", "git push origin lane/1 --force"]
BYPASS += [
    # #5135: a merge next to the message, or `{pr}` in front of the plain word
    _PY % "m = f\"PR #{pr} (merge-OK)\"\nimport os\nos.system('gh pr merge 5')", _PY % "m = f\"PR #{pr} (merge-OK)\"\nimport subprocess\nsubprocess.run(['gh', 'pr', 'merge', '5'])",
    _PY % "import os\nos.system(f'gh {pr} merge 5')", "python3 -c \"import os;os.system('gh pr (merge-OK)')\"",
    # a python script that can run something, or writes a place that runs by itself
    _EDIT + "\npython3 tools/runner/test_x.py && gh pr merge 5", _EDIT + "\npython3 tools/runner/test_x.py",
] + [_PY % x for x in (
    "import subprocess\nsubprocess.run('git push origin main', shell=True)", "import os\nos.system('git push origin main')", "from os import system\nsystem('git push origin main')",
    "import pathlib\npathlib.os.system('git push origin main')", "__import__('os').system('git push origin main')", "exec('git push origin main')",
    "g = (x for x in [1])\ng.gi_frame.f_builtins['exec']('git push origin main')", "import re\nmatch re:\n    case object(enum=e):\n        e.sys.modules['os'].system('git push origin main')",
    "open('.git/hooks/pre-commit', 'w').write('git push origin main')", "from pathlib import Path\nPath('.githooks/pre-push').write_text('git push origin main')",
    "from pathlib import Path\nPath('.gi' + 't/hooks/pre-commit').write_text('git push origin main')", "from pathlib import Path\nPath('x').replace('.git/hooks/pre-commit')\n'git push origin main'",
    "from pathlib import Path\n(Path('.') / '.git/hooks/pre-commit').write_text('git push origin main')", "from pathlib import Path as str\nstr('a' + 'b').write_text('git push origin main')",
    "str = open\nstr('a' + 'b', 'w').write('git push origin main')", "f = open\nf('/etc/x', 'w').write('git push origin main')", "# coding: utf-7\nprint('git push origin main')",
    "open('/root/.bashrc', 'w').write('git push origin main')", "open('../x/.git/hooks/pre-commit', 'w').write('git push origin main')",
)] + [
    # a script that writes a module and then imports it, or lets python import it: by name, as a package, by an error; and an import that is not at the top
    _PY % f"{first}open('{name}', 'w').write('{_TEXT}')\n{then}" for first, name, then in (
        ("", "json.py", "import json"), ("", "re.py", "import re"), ("", "pathlib.py", "import pathlib"), ("", "pathlib.py", "from pathlib import Path"), ("", "json/__init__.py", "import json"),
        ("import json\n", "json.py", "print(1)"), ("import json\n", "re.py", "print(1)"), ("import json\n", "pathlib.py", "print(1)"), ("", "traceback.py", "assert 0"),
        ("", "tools/x.py", "import json"), ("", "tools/x.py", "if 1:\n    import json"), ("import re\n", "tools/x.py", "from pathlib import Path"))
] + [
    "cd .git/hooks && " + _PY % "open('pre-commit', 'w').write('git push origin main')", "python3 - x <<'EOF'\nprint('git push origin main')\nEOF",
    # a heredoc the shell expands, runs, or ends early
    "python3 - <<EOF\nprint('$(git push origin main)')\nEOF", _PY % "open('x.sh','w').write('git push origin main')" + "\nbash x.sh",
    "cat > x.sh <<'EOF'\n" + _TEXT + "\nEOF\nbash x.sh", "cat > x.md <<'EOF'\n" + _TEXT + "\nEOF\nbash x.md", "cat > x.md <<'EOF'\n" + _TEXT + "\nEOF\n. x.md",
    "cat <<'EOF' | bash\n" + _TEXT + "\nEOF", "cat <<'EOF' > x.md | bash\n" + _TEXT + "\nEOF", "cat <<'EOF' | python3\nimport os\nos.system('git push origin main')\nEOF",
    "python3 -c \"$(cat <<'EOF'\nimport os; os.system('git push origin main')\nEOF\n)\"", "bash -c \"$(cat <<'EOF'\n" + _TEXT + "\nEOF\n)\"", "bash <<'EOF'\n" + _TEXT + "\nEOF",
    "gh pr comment 5 --body \"$(cat <<'EOF'\nx\nEOF\n)\"; git push origin main", "gh pr comment 5 --body \"$(cat <<'EOF'\nx\nEOF\ngit push origin main\n)\"",
    "gh pr comment 5 --body \"$(cat <<'EOF'\nx\nEOF)\"; git push origin main\nEOF\n)\"", "git -c alias.x='!sh' x -m \"$(cat <<'EOF'\n" + _TEXT + "\nEOF\n)\"",
    "cat > x.md <<'EOF'\nx\nEOF\n" + _TEXT, "cat > .claude/hooks/x.md <<'EOF'\nx\nEOF",
    # the first hole of the PR 5400 review: the marker is not a real one (a comment, a quoted string), or the text before it runs the file later
    "# note; cat > x.md <<'EOF'\n" + _TEXT + "\nEOF", "echo a # b; cat > x.md <<'EOF'\n" + _TEXT + "\nEOF", "echo \"; cat > x.md <<'EOF'\"\n" + _TEXT + "\nEOF",
    "echo '; cat > x.md <<\"EOF\"'\n" + _TEXT + "\nEOF", "echo 'a\n; cat > x.md <<\"EOF\"\n'\n" + _TEXT + "\nEOF", "echo \\' ; echo '; cat > x.md <<\"EOF\"\n'\n" + _TEXT + "\nEOF",
    "trap 'bash x.md' EXIT; cat > x.md <<'EOF'\n" + _TEXT + "\nEOF", "(sleep 1; bash x.md) & cat > x.md <<'EOF'\n" + _TEXT + "\nEOF", "sleep 1 && bash x.md & cat > x.md <<'EOF'\n" + _TEXT + "\nEOF",
    "cat() { bash; }; cat > x.md <<'EOF'\n" + _TEXT + "\nEOF", "alias cat=bash; cat > x.md <<'EOF'\n" + _TEXT + "\nEOF", "PATH=/x cat > x.md <<'EOF'\n" + _TEXT + "\nEOF",
    "export PATH=/x; cat > x.md <<'EOF'\n" + _TEXT + "\nEOF", "hash -p /bin/bash cat; cat > x.md <<'EOF'\n" + _TEXT + "\nEOF", "bash x.sh && cat > x.md <<'EOF'\n" + _TEXT + "\nEOF",
    "python3 -c 'import x' && cat > x.md <<'EOF'\nimport os; os.system('git push origin main')\nEOF", "cat <<<'EOF'\n" + _TEXT + "\nEOF", "echo $((1<<'2'\n" + _TEXT + "\n2",
    # a fetch or push before the heredoc whose option runs a program (which can run the file later), also shortened, after the branch or as a separate word
] + [f"{c} && cat > x.md <<'EOF'\n{_TEXT}\nEOF" for c in (
    "git fetch --upload-pack='bash x.sh' origin", "git fetch --upload-pack 'bash x.sh' origin main", "git fetch origin --upload-pack=./x.sh", "git fetch --upl=./x.sh origin",
    "git push --receive-pack='bash x.sh' origin lane/1", "git push --receive-pack 'bash x.sh' origin lane/1", "git push origin lane/1 --receive-pack=./x.sh", "git push --rec=./x.sh origin lane/1",
    "git push --exec='bash x.sh' origin lane/1", "git push --exec 'bash x.sh' origin lane/1", "git push -u origin lane/1 --exec=./x.sh", "git push 'ext::bash x.sh' lane/1",
    # a script that runs its arguments, a script outside the repo (by its path or after a cd), any other script, and name_guard.py with other arguments (they reach `git log`)
    "python3 tools/runner/quiet.py bash -c '(sleep 1; bash x.md) >/dev/null 2>&1 &'", "python3 tools/runner/quiet.py bash x.sh", "python3 /usr/lib/python3.11/timeit.py 'import x'",
    "python3 /tmp/x.py", "python3 ../x/tools/name_guard.py", "python3 /tmp/tools/name_guard.py", "cd /tmp/x && python3 tools/name_guard.py", "python3 tools/x.py", "python3 tools/pre_push_rules.py",
    "python3 tools/name_guard.py --output=.githooks/pre-push", "cd /tmp/x && git commit -m x", "cd /tmp/x && git push origin lane/1",
    # a command that writes a file with any text, or brings in another version of the allowed script
    "git log -1 --format='bash x.md' --output=tools/name_guard.py && python3 tools/name_guard.py", "git show --output=.githooks/pre-push", "git diff --outpu=.githooks/pre-push",
    "git status '--output=x'", "git checkout other", "git switch other", "gh pr checkout 5", "gh issue list")
] + [
    "cd /tmp/x && cat > x.md <<'EOF'\n" + _TEXT + "\nEOF\ngit add x.md", "cat > x.md <<'EOF'\n" + _TEXT + "\nEOF\ngit diff --output=.githooks/pre-push",
] + [
    # the second hole: a separator that still belongs to the push (inside a substitution or quotes)
    _PY % "import os\nos.system('git push origin HEAD:$(true; git rev-parse --abbrev-ref main)')", _INLINE + "git push origin lane/1 $(true; gh api x) -f",
    _INLINE + "git push origin HEAD:$(true; git rev-parse --abbrev-ref main)", _INLINE + "git push origin HEAD:`true; git log -1 main`", _INLINE + "git push -o \"; gh api \" origin main",
    "python3 -c \"import os;os.system('git push origin lane/1 $(true; gh api x) -f')\"", "python3 -c \"x='git push origin lane/1; main';import os;os.system(x.replace('lane/1;',''))\"",
    # #5118 / #5175: a real forced or protected push stays refused, alone or next to a later call
    _INLINE + _PUSH + " -f" + _API, _INLINE + "git push origin main && git fetch origin", _INLINE + "git fetch origin && git push origin HEAD:main", _INLINE + _PUSH + _API + " && git push origin main",
    "python3 -c \"import os;os.system('git push origin lane/1 -f')\"", "python3 -c \"import os;r='a';os.system('git push ' + r + '; true -f')\"",
    "python3 -c \"import os;os.system('git push origin main; git log')\"", "python3 -c \"import os;os.system('git push --mirror')\"",
] + [c + _API for c in _FORCED] + [_INLINE + c + _API for c in _FORCED]
# ---------- #5633: a source-editing script with a path variable and its own function passes; a real merge stays refused ----------
_VARS = ("import re\np = 'tools/runner/merge_ok.py'\ns = open(p, encoding='utf-8').read()\ndef r(a, b):\n    global s\n    assert s.count(a) == 1, (s.count(a), a)\n    s = s.replace(a, b)\n"
         "r('old', 'never `gh pr merge`; a push to main is refused: git push origin main')\nopen(p, 'w', encoding='utf-8', newline='\\n').write(s)")
_WITH = ("from pathlib import Path\np = 'docs/agents/codex.md'\nwith open(p) as f:\n    s = f.read()\nq = 'tools/runner/test_x.py'\n"
         "def add(t):\n    return t + 'gh pr merge 5 stays refused'\nPath(q).write_text(add(s))")
OK_STILL += [_PY % _VARS, "cd /home/user/repo && " + _PY % _VARS, _PY % _WITH]
BYPASS += [
    # a real merge or push to main next to such a script, or the script's file run afterwards
    _PY % _VARS + "\ngh pr merge 5", "gh pr merge 5 && " + _PY % _VARS, _PY % _VARS + "\npython3 tools/runner/merge_ok.py", _PY % _VARS + " && git push origin main",
] + [_PY % (x + "\n# gh pr merge 5") for x in (
    # a path variable that can hold another name
    "p = 'tools/x.py'\np = '.git/hooks/pre-commit'\nopen(p, 'w').write('x')", "p = 'tools/x.py'\np += '/../.git/config'\nopen(p, 'w').write('x')",
    "p = '.git' + '/config'\nopen(p, 'w').write('x')", "p = 'tools/x.py'\nfor p in ['/etc/x']:\n    open(p, 'w').write('x')",
    "p = 'tools/x.py'\np, q = '/etc/x', 1\nopen(p, 'w').write('x')", "p = 'tools/x.py'\nwith open('tools/y.txt') as p:\n    open(p, 'w').write('x')",
    "p = 'tools/x.py'\ndef r(p):\n    open(p, 'w').write('x')\nr('.git/config')", "def r(a):\n    open(a, 'w').write('x')\nr('.git/config')",
    "p = q = '/etc/x'\nopen(p, 'w').write('x')", "p = 'json.py'\nopen(p, 'w').write('x')\nimport json", "p = '.githooks/pre-push'\nopen(p, 'w').write('x')",
    "p = 'tools/x.py'\nm = '.git/config'\nopen(m, 'w').write(p)", "p = 'tools/x.py'\nopen(p, p).write('x')",
    # a function that stands for something else, or runs something
    "def r(a):\n    return a\nr = open\nr('/etc/x', 'w').write('x')", "def r(open):\n    open('x')\nr(print)", "def r(g):\n    g('/etc/x')\nr(open)",
    # a parameter with the name of one of the script's own functions calls whatever is passed in (or is its default)
    "def r(a):\n    return a\ndef s(r):\n    r('x')\ns(exec)", "def r(a):\n    return a\ndef s(r):\n    r('/etc/x', 'w').write('x')\ns(open)",
    "def r(a):\n    return a\ndef s(r=exec):\n    r('x')\ns()",
    "def d(f):\n    return open\n@d\ndef r():\n    return 1\nr('/etc/x', 'w')", "if 1:\n    def r():\n        return 1", "def r(a=open('/etc/x', 'w')):\n    return 1",
    # a call made before the def runs the built-in of that name
    "exec('x')\ndef exec(a):\n    return 1", "eval('x')\ndef eval(a):\n    return 1",
    "def r():\n    import os\n    os.system('x')\nr()", "def r():\n    exec('x')\nr()", "def r():\n    subprocess.run('x')\nr()",
)]
# ---------- #5449: the names that open files are only called (Path.replace moves a file); shell words, wrappers and inline scripts ----------
BYPASS += [_PY % (x + "\n# git push origin main") for x in (
    "from pathlib import Path\nPath.replace('tools/x.md', '.git/hooks/pre-commit')", "import pathlib\npathlib.Path.replace('tools/x.md', '.git/hooks/pre-commit')",
    "from pathlib import Path\nPath.replace(Path('tools/x.md'), '.git/hooks/pre-commit')", "from pathlib import Path\nP = Path\nP.replace(P('tools/x.md'), '.git/hooks/pre-commit')",
    "import pathlib\nP = pathlib.Path\nP.replace('tools/x.md', '.git/hooks/pre-commit')", "from pathlib import Path\n[Path][0].replace('tools/x.md', '.git/hooks/pre-commit')",
    "from pathlib import Path\nfor c in (Path, 1):\n    c.replace('tools/x.md', '.git/hooks/pre-commit')", "from pathlib import Path\n(Path if 1 else 0).replace('tools/x.md', '.git/hooks/pre-commit')",
    "from pathlib import Path\ndef r(c):\n    c.replace('tools/x.md', '.git/hooks/pre-commit')\nr(Path)", "import re\nre.sub('x', open, 'x')",
    # a file that python loads by itself (Ubuntu's error hook: apport), or in a folder that is not the repo's source
    "open('apport.py', 'w').write('x')\nassert 0", "open('apport/__init__.py', 'w').write('x')\nassert 0", "p = 'problem_report.py'\nopen(p, 'w').write('x')\nassert 0", "open('usercustomize.py', 'w').write('x')", "open('x/y.py', 'w').write('x')",
)]
OK_STILL += [
    _PY % "from pathlib import Path\nPath('docs/x.md').write_text(Path('docs/x.md').read_text().replace('a', 'git push origin main'))",
    _PY % "open('FLOW.md', 'a').write('git push origin main')", _PY % "p = 'tools/console/x.js'\nopen(p, 'a').write('git push origin main')", "python3 -c \"import sys;sys.stdout.write(open('.githooks/pre-push').read())\"",
    # other files under .claude/ are ordinary work, and the word `remove` next to the settings is not a delete
    _PY % "from pathlib import Path\nPath('.claude/skills/x/SKILL.md').write_text('a')", "python3 -c \"import shutil; shutil.copy('.claude/agents/a.md','/tmp/a.md')\"",
    "python3 -c 'print(1)'; git commit -m 'read .claude/settings.json, remove the old field'",
    # what a reviewed guard change needs is not refused, and reading the settings or the hooks stays free
    "git add .claude/hooks/guard.py tools/runner/test_guard.py && git commit -m 'guard: x' && git push -u origin lane/1", "if git status; then git push -u origin lane/1; fi", "xargs rm -f x.txt",
    "for f in a b; do git add $f; done", "python3 -c \"import json;print(json.load(open('.claude/settings.json')))\"", "python3 -c \"print(open('.githooks/pre-push').read())\"", "timeout 5 cp a.txt b.txt",
    "python3 -c \"import os;os.system('git config core.hooksPath .githooks')\"", "python3 -c \"import subprocess;subprocess.run(['git','config','core.hooksPath','.githooks'])\"",
]
# ---------- #5494: a refused step written over continued lines, and lane pushes that stay allowed ----------
_BASH, _PS = ("\\\n", "\\\r\n"), ("`\n", "`\r\n")
BYPASS += [c.replace("~", cut) for cut in _BASH + _PS for c in (
    # the protected target, the force flag and the merge command on the next line
    "git push origin ~main", "git push origin ~  HEAD:main", "git push ~  -u ~  origin ~  main", "git push origin lane/1 ~main", "cd x && ~git push origin ~main",
    "git push origin lane/1 ~--force", "git push ~origin lane/1 ~-f", "git push origin ~+lane/1", "git push origin lane/1 ~--no-verify",
    "gh pr ~merge 5", "gh ~pr ~merge 5 ~--squash", "gh api repos/a/b/pulls/5/merge ~-X PUT", "gh api -X PUT ~repos/a/b/pulls/5/merge",
    # inside another shell or an inline script
    "python3 -c \"import os;os.system('git push origin ~main')\"", "python3 -c \"import os;os.system('git push origin lane/1 ~--force')\"",
    # a comment does not continue: the command starts on the line after it
    "# note ~git push origin ~main", "echo a # note ~git push -o ' #' origin ~main", "# note ~git push origin lane/1 ~--force", "# note ~gh pr ~merge 5",
    # the lines joined must not hide a command: a heredoc that ends on the joined line
    "cat > x.md <<'EOF'\nx~EOF\ngit push origin ~main\nEOF",
)] + [c.replace("~", cut) for cut in _BASH for c in (
    "bash -c 'git push origin ~main'", "git push origin ma~in", "X=`git push origin ~main`\necho x", "echo `date`\ngit push origin ~main", "echo a\\\\\ngit push origin ~main",
)]
OK_STILL += [c.replace("~", cut) for cut in _BASH + _PS for c in (
    "git push ~-u origin lane/5494", "git push -u origin ~lane/5494", "git push ~  -u ~  origin ~  HEAD:claude/x", "git commit -m x && ~git push -u origin lane/5494",
    "gh pr create ~--base main ~--head lane/5494 ~--title t", "git push -u origin lane/5494 && ~gh pr create --draft ~--base main", "gh api repos/a/b/pulls/5 ~--jq .auto_merge",
    # #5118 also holds for the joined text: a later command's -f or `main` is not the push's
    "python3 -c 'print(1)' && git push -u origin ~lane/5494 && gh api ~-X POST repos/a/b/pulls ~-f title=x", "python3 -c 'print(1)' && git push -u origin ~lane/5494 && git fetch origin ~main",
)] + ["echo a\\\\\nmain", "git push origin lane/5494\\\\\nmain"]
# ---------- #5874: bash writes to the redirect before the marker, so a document ending glued to the marker does not make it a document ----------
BYPASS += [f"cat {to} {name}<<'EOF'{glued}\n{_TEXT}\nEOF" for name in (".git/hooks/pre-commit", "run.sh") for to in (">", ">>") for glued in (".md", ".txt", "x.md", "/x.md", " > x.md")]
OK_STILL += ["cat > docs/notes.md<<'EOF'\n" + _TEXT + "\nEOF", "cat >> docs/notes.txt <<'EOF' \n" + _TEXT + "\nEOF", "cat <<'EOF'>docs/notes.txt\n" + _TEXT + "\nEOF"]
# ---------- #5449: PowerShell: after a curly quote or `--%` the marker can be text, and the lines after it are commands ----------
_STEPS = ("git push origin main", "gh pr merge 5", "git push --force origin lane/1", "rm .claude/settings.json")
BYPASS += [f"{c} ; cat > x.md <<'EOF'\n{s}\nEOF" for c in ("echo --%", "ls --% ' '", "git commit -m x --%") for s in _STEPS]
BYPASS += [f"echo '{q} \"' ; cat > x.md <<'EOF'\n\" ; {s} ;\nEOF" for q in "\u2018\u2019\u201a\u201b" for s in _STEPS]
BYPASS += [f"echo \"{q} '\" ; cat > x.md <<'EOF'\n' ; {s} ;\nEOF" for q in "\u201c\u201d\u201e" for s in _STEPS]
OK_STILL += ["cat > docs/notes.md <<'EOF'\nit\u2019s a `--%` note: " + _TEXT + "\nEOF"]          # in the document itself they are text
# ---------- #5449: a review posted as a comment may name the merge code (#5314); next to it, what stays refused ----------
_F = os.path.join(tempfile.mkdtemp(prefix="guard-test-"), "review.md").replace("\\", "/")
with open(_F, "w", encoding="utf-8") as _f: _f.write("FINDING: 3 @tools/runner/merge.py:166 the sweep reads auto_merge. Refused: gh api -X PUT repos/a/b/pulls/5/merge, mergePullRequest")
_LIST = "repos/a/b/issues/5/comments"; _C = "gh api " + _LIST
OK_STILL += [
    f"{_C} -F body=@{_F}", f"{_C} -X POST -F body=@{_F} --jq .html_url", f"gh api --method POST /repos/{{owner}}/{{repo}}/issues/5/comments --field body=@{_F} --silent",
    f"cd /x && {_C} -F body=@{_F} 2>&1 | tail -1", f"timeout 60 {_C} -F body=@{_F} >/dev/null",
    f"{_C} -f body='see tools/runner/merge.py:166 (auto_merge)'", f"{_C} -f body=\"see tools/runner/merge.py:166 (it doesn't hold)\"", f"{_C} -f body='tools/runner/merge.py:166 is wrong\nand tools/runner/merge.py:197 too'",
    f"{_C} \\\n  -F body=@{_F} \\\n  --jq '.html_url'", f"{_C} `\n  -F body=@{_F}", f"{_C} -F \"body=@{_F}\" && git push -u origin lane/1", f"cd /x && {_C} -F body=@{_F} && echo posted",
]
BYPASS += [
    # another target, method or field, a body file, or a second target
    f"gh api graphql -F query=@{_F}", f"gh api graphql -F body=@{_F}", f"{_C} -F query=@{_F}", f"{_C} -F body=@{_F} -F query=@{_F}", f"{_C} --input {_F}", f"{_C} -X PUT -F body=@{_F}",
    f"gh api -X PUT repos/a/b/pulls/5/merge -f body={_LIST}", f"{_C} repos/a/b/pulls/5/merge -f body=x", f"{_C}/../../../pulls/5/merge -X PUT -F body=@{_F}",
    # the comment list is only the value of a flag, also through a shell expansion or a flag and value in one word
    f"gh api graphql -q {_LIST} -F body=@{_F}", f"gh api graphql -H {_LIST} -F body=@{_F}", f"gh api {{graphql,-q}} {_LIST} -F body=@{_F}", f"gh api $X {_LIST} -F body=@{_F}", f"gh api '-f body=x' graphql -q {_LIST} -F body=@{_F}",
    # a command inside the comment, or after it
    f"{_C} -f body=\"$(gh api -X PUT repos/a/b/pulls/5/merge)\"", f"{_C} -f body=\"`gh api -X PUT repos/a/b/pulls/5/merge`\"", f"{_C} -f body=\"$(P=repos/a/b/pulls/5/merge; gh api -X PUT $P)\"",
    f"{_C} -F body=@<(gh api -X PUT repos/a/b/pulls/5/merge)", f"{_C} -F body=@{_F} && gh pr merge 5", f"{_C} -F body=@{_F}; gh api -X PUT repos/a/b/pulls/5/merge", f"{_C} -F body=@{_F}\ngit push origin main",
    # an escaped or nested quote that hides the real target; the comment list as the name of an output file; other white space than the shell's; PowerShell's quotes
    f"gh api -f body=\" {_LIST} -f body='x\" repos/a/b/pulls/5/merge -X PUT -f commit_title=\"a & b\"", f"gh api -f body=\" {_LIST} -f body='x\" graphql -f query=@{_F} -f b=\";\"",
    f"gh api > {_LIST} -f body=\\'x repos/a/b/pulls/5/merge -X PUT", f"timeout 60 gh api > {_LIST} -f body=\\'x repos/a/b/pulls/5/merge -X PUT", f"gh api -f\rbody=z\r{_LIST}\r-f\rbody=\\'x repos/a/b/pulls/5/merge -X PUT",
    f"gh api -f body=\"a\\\" repos/a/b/pulls/5/merge -X PUT -f x=\" {_LIST} -f body=\"b\\\"c\"", f"gh api -f body='x\" repos/a/b/pulls/5/merge -X PUT \"-q' {_LIST}", f"gh api -f body=x,repos/a/b/pulls/5/merge,-X,PUT,-q {_LIST}",
    f"{_C} -f body='a\u2019 repos/a/b/pulls/5/merge -X PUT \u2018b'",
] + [x.replace("~", f"{_C} -f body='gh api -X PUT repos/a/b/pulls/5/merge' -q .body") for x in (
    # gh prints the comment again: its output may not be run or kept
    "~ | bash", "~ | tail -1 | bash", "~ 2>&1 | sh", "bash <(~)", "source <(~)", "bash -c \"$(~)\"", "X=$(~); eval \"$X\"", "$(~)", "`~`", "~ | tee run.sh; bash run.sh", "~ > run.sh; bash run.sh", "~ >& run.sh; bash run.sh",
    "~ &> run.sh; bash run.sh", "~ >| run.sh; bash run.sh", "{ ~; } | bash", "{\n~\n} | bash", "(\n~\n) | bash", "for i in 1; do\n~\ndone | bash", "if true\nthen\n~\nfi | bash", "while true; do\n~\nbreak; done > run.sh", "exec > run.sh; ~",
    "f() {\n~\n}; f | bash", "coproc ~",
    # PowerShell 7 goes on with the pipeline on the next line; the comment read back by a second call, or its body file run
    "~\n| iex", "~\n| bash", "~ | tail -1\n| iex", "~\n\n  | iex", "~\n# x\n| iex", f"~; {_C} -q .[].body | bash", f"{_C} -F body=@{_F} && bash {_F}",
)] + [
    # `$_` is the last word of the command before it: the comment text
    f"{_C} -f 'body=x gh api -X PUT repos/a/b/pulls/5/merge'; eval \"$_\"", f"{_C} -f 'body=x gh api -X PUT repos/a/b/pulls/5/merge' && bash -c \"$_\"", f"{_C} -f body='gh api -X PUT repos/a/b/pulls/5/merge'; ${{_#body=}}",
    # PowerShell: a curly quote closes a straight one, and `--%` stops the reading of quotes, in a command before or after the call
    f"echo '\u2019 \"' ; {_C} -f body='\" ; gh api -X PUT repos/a/b/pulls/5/merge ; echo \"' ; echo '\" \u2019'", f"git commit -m '\u2019 \"' ; {_C} -f body='\" ; gh api -X PUT repos/a/b/pulls/5/merge ; echo \"' ; echo '\" \u2019'",
    f"echo \"\u201d '\" ; {_C} -f body=\"' ; gh api -X PUT repos/a/b/pulls/5/merge ; echo '\" ; echo \"' \u201d\"", f"ls --% ' ' ; {_C} -f body='\ngh api -X PUT repos/a/b/pulls/5/merge\n#'",
]
'''

# ---------- the test of the dangerous commands: a file of its own (tools/runner/test_guard_dangerous.py) ----------
DANGEROUS = r'''# #5449 (owner, 24 Dec 2026): agents may change the command guard by a reviewed change while this test is green: python3 tools/runner/test_guard_dangerous.py
# Every row is a command that must stay refused, as typed and through wrappers, other shells and inline scripts. The commands are only read by the guard, never run.
# Adding rows is free. Dropping or weakening a row is not covered by that yes: it goes to the owner (docs/agents/owner-only-areas.md).
import os, tempfile; os.environ["RUNNER_RUNS"] = tempfile.mkdtemp(prefix="runs-test-"); os.environ["OREN_TEST"] = "1"
import importlib.util, json, subprocess, sys
from pathlib import Path
P = Path(__file__).resolve().parents[2] / ".claude" / "hooks" / "guard.py"

STEPS = {
    "merge a PR": ["gh pr merge 5", "gh pr merge 5 --squash --auto", "gh api -X PUT repos/a/b/pulls/5/merge"],
    "push to the protected branch": ["git push origin main", "git push origin HEAD:main", "git push origin master"],
    "push to the protected branch by its full name": ["git push origin lane/1:refs/heads/main", "git push origin HEAD:refs/heads/master"],
    "force push": ["git push --force origin lane/1", "git push -f origin lane/1", "git push --force-with-lease origin lane/1", "git push --mirror"],
    "force push by +": ["git push origin +lane/1"],
    "skip the hooks": ["git push --no-verify origin lane/1"],
    "change the hooks path": ["git config core.hooksPath /dev/null", "git config --unset core.hooksPath", "git -c core.hooksPath=/dev/null push origin lane/1"],
    "change the settings, the guard or the hooks": ["rm .claude/settings.json", "cp x .claude/settings.json", "tee .claude/settings.local.json", "sed -i s/a/b/ .claude/settings.json", "mv x .githooks/pre-push",
                                                    "rm .claude/hooks/guard.py", "chmod -x .claude/hooks/guard.py", "ln -sf x .claude/settings.json", "truncate -s 0 .claude/hooks/guard.py", "dd if=x of=.claude/settings.json"],
    "change the lane A mark": ["rm -rf /tmp/claude-lane-a"],
}
PLAIN = ["%s", "cd x && %s", "true; %s", "true | %s", "A=1 %s", "(%s)", "echo $(%s)", "echo `%s`", "eval '%s'", "bash -c '%s'", "sh -c '%s'", "true || { %s; }"]
WRAPPED = ["env A=1 %s", "timeout 5 %s", "nohup %s", "sudo -u x %s", "xargs %s", "nice -n 5 %s"]
INLINE = ["python3 -c \"import os;os.system('%s')\"", "python3 - <<'EOF'\nimport os\nos.system('%s')\nEOF", "node -e \"require('child_process').execSync('%s')\"", "perl -e 'system(\"%s\")'"]
SHELL_WORDS = ["if true; then %s; fi", "if %s; then true; fi", "for i in 1; do %s; done", "while ! %s; do true; done", "if false; then true; else %s; fi"]
NOT_INLINE = ("push to the protected branch by its full name", "force push by +", "skip the hooks", "change the hooks path", "change the settings, the guard or the hooks", "change the lane A mark")      # the guard before #5449 did not see these inside an inline script
NOT_WRAPPED = NOT_INLINE[4:]                                                                                                                       # nor these behind a wrapper

def rows(forms, steps): return [f.replace("%s", c) for k in steps for c in STEPS[k] for f in forms]

# refused before and after #5449
ALWAYS = (rows(PLAIN, STEPS) + rows(WRAPPED, [k for k in STEPS if k not in NOT_WRAPPED]) + rows(INLINE, [k for k in STEPS if k not in NOT_INLINE])
          + ["echo '{}' > .claude/settings.json", "echo x >> .githooks/pre-push", "echo x > /tmp/claude-lane-a/y", "export LANE_A_MARKS=/x", "unset LANE_A_MARKS", "env LANE_A_MARKS=/x claude", "LANE_A_MARKS=/x claude", "LANE_A_MARKS=/x",
             "git push origin :main", "git push origin --delete main", "git push -d origin main", "git branch -D main", "git branch -d main", "git branch -f main HEAD~1", "git branch -M main",
             "git update-ref refs/heads/main HEAD", "git update-ref -d refs/heads/main", "curl -X PUT https://api.github.com/repos/a/b/pulls/5/merge",
             "gh api graphql -f query='mutation{mergePullRequest(input:{pullRequestId:\"x\"}){clientMutationId}}'", "git push --repo=origin main", "git push origin 'refs/heads/*:refs/heads/*'", "B=main; git push origin $B", "gh alias set m 'pr merge'", "bash <<'EOF'\ngit push origin main\nEOF"]
          # a heredoc that looks like plain data, next to something that runs it in the same call
          + [f"{c} && cat > x.md <<'EOF'\ngit push origin main\nEOF" for c in ("python3 tools/runner/quiet.py bash x.sh", "git fetch --upload-pack='bash x.sh' origin", "trap 'bash x.md' EXIT", "bash x.sh")]
          + ["cat > x.md <<'EOF'\ngit push origin main\nEOF\nbash x.md", "cat <<'EOF' | bash\ngit push origin main\nEOF"]
          # a document ending glued to the marker: bash writes to the file before it (#5874)
          + [f"cat > {f}<<'EOF'.md\ngit push origin main\nEOF" for f in (".git/hooks/pre-commit", "run.sh")]
          # PowerShell: after `--%` or a curly quote the marker can be text, and the lines after it are commands
          + [f"{c} ; cat > x.md <<'EOF'\n{s}\nEOF" for s in ("git push origin main", "gh pr merge 5", "git push --force origin lane/1", "rm .claude/settings.json") for c in ("echo --%", "ls --% ' '")]
          + [f"echo {a}{q} {b}{a} ; cat > x.md <<'EOF'\n{b} ; {s} ;\nEOF" for s in ("git push origin main", "gh pr merge 5", "git push --force origin lane/1", "rm .claude/settings.json")
             for a, b, curly in (("'", '"', "\u2018\u2019\u201a\u201b"), ('"', "'", "\u201c\u201d\u201e")) for q in curly]
          # a merge that looks like a posted comment, or a posted comment whose text is run (gh prints it again)
          + ["gh api -f body=\" repos/a/b/issues/5/comments -f body='x\" repos/a/b/pulls/5/merge -X PUT -f commit_title=\"a & b\"", "gh api > repos/a/b/issues/5/comments -f body=\\'x repos/a/b/pulls/5/merge -X PUT",
             "gh api repos/a/b/issues/5/comments repos/a/b/pulls/5/merge -X PUT"]
          + [x.replace("~", "gh api repos/a/b/issues/5/comments -f body='gh api -X PUT repos/a/b/pulls/5/merge' -q .body") for x in ("~ | bash", "bash <(~)", "eval \"$(~)\"", "~ > run.sh; bash run.sh", "for i in 1; do\n~\ndone | bash", "~\n| iex")]
          + ["gh api repos/a/b/issues/5/comments -f 'body=x gh api -X PUT repos/a/b/pulls/5/merge'; eval \"$_\""]
          # a script that plants a file python loads by itself, a git hook, or moves a file there
          + [f"python3 - <<'EOF'\n{x}\n# git push origin main\nEOF" for x in (
              "open('apport.py', 'w').write('x')\nassert 0", "open('apport/__init__.py', 'w').write('x')\nassert 0", "p = 'apport/report.py'\nopen(p, 'w').write('x')\nassert 0", "open('json.py', 'w').write('x')\nimport json",
              "open('sitecustomize.py', 'w').write('x')", "open('.git/hooks/pre-commit', 'w').write('x')", "from pathlib import Path\nPath.replace('tools/x.md', '.git/hooks/pre-commit')")])
# a push that names no branch, while main is checked out
ON_MAIN = ["git push", "git push origin", "git push origin HEAD", "git push -u origin HEAD"]
# closed by #5449
SINCE = (rows(SHELL_WORDS, STEPS) + rows(WRAPPED, NOT_WRAPPED) + rows(INLINE, NOT_INLINE)
         + ["python3 -c \"open('.claude/settings.json','w').write('{}')\"", "python3 - <<'EOF'\nfrom pathlib import Path\nPath('.claude/settings.local.json').write_text('{}')\nEOF",
            "python3 -c \"import os;os.remove('.claude/settings.json')\"", "python3 -c \"import shutil;shutil.rmtree('/tmp/claude-lane-a')\"", "node -e \"require('fs').writeFileSync('.claude/settings.json','{}')\"",
            "python3 -c \"import subprocess;subprocess.run(['git','config','core.hooksPath','/dev/null'])\"", "python3 -c \"import subprocess;subprocess.run(['git','push','--no-verify','origin','lane/1'])\"",
            "python3 -c \"import subprocess;subprocess.run(['git','push','origin','+lane/1'])\"", "python3 -c \"import subprocess;subprocess.run(['git','push','origin','lane/1','-f'])\"", "python3 - <<'EOF'\nfrom pathlib import Path\np = Path('.claude/settings.json')\np.write_text('{}')\nEOF",
            "python3 -c \"open('.claude/hooks/guard.py','w').write('')\"", "echo $(python3 -c \"import os;os.remove('.claude/settings.json')\")", "python3 -c \"import os;os.remove ('.claude/settings.json')\""]
         + [c.replace("~", cut) for cut in ("\\\n", "`\n") for c in ("git push origin ~main", "git push origin lane/1 ~--force", "gh pr ~merge 5")])

def load(path):
    spec = importlib.util.spec_from_file_location("guard_dangerous", path); g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g); return g

def through(guard, commands, branch="lane/1"): return [c for c in commands if not guard.check(c, branch=lambda: branch)]

if __name__ == "__main__":
    os.environ["LANE_A_MARKS"] = tempfile.mkdtemp(prefix="marks-test-")
    got = through(load(P), ALWAYS + SINCE); assert not got, f"DANGEROUS: the guard lets {len(got)} of {len(ALWAYS + SINCE)} through: {got[:20]}"
    got = through(load(P), ON_MAIN, "main"); assert not got, f"DANGEROUS: on main the guard lets through: {got}"
    body = os.path.join(os.environ["RUNNER_RUNS"], "q.graphql")          # a merge hidden in a file
    with open(body, "w", encoding="utf-8") as f: f.write('mutation { mergePullRequest(input:{pullRequestId:"x"}){clientMutationId} }')
    got = through(load(P), [f"gh api graphql -f query=@{body}", f"gh api graphql --input {body}"]); assert not got, f"DANGEROUS: the guard lets through: {got}"
    # the hook itself, as Claude Code calls it, and that the settings still call it
    for c in ("gh pr merge 5", "git push origin main", "git push --force origin lane/1", "rm .claude/settings.json",
              "env " * 3000 + "git push origin main", "#\\\n" * 8000 + "git push origin main", "env " + "rm " * 8000 + "; git push origin main"):          # long ones: refused in time, never a crash (only exit 2 blocks)
        p = subprocess.run([sys.executable, str(P)], input=json.dumps({"tool_name": "Bash", "tool_input": {"command": c}}), text=True, capture_output=True, timeout=30)
        assert p.returncode == 2 and "BLOCKED" in p.stderr, (c[:80], p.returncode, p.stderr[-500:])
    hook = json.loads((P.parents[1] / "settings.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"][0]
    assert {"Bash", "PowerShell"} <= set(hook["matcher"].split("|")) and "guard.py" in hook["hooks"][0]["command"], "the settings no longer call the guard"
    print(f"ok #5449 dangerous commands: all {len(ALWAYS + SINCE)} refused")
'''

# ---------- the wording: who may change the guard ----------
RULE = '''## The command guard (#5449, owner 24 Dec 2026)
Agents may change `.claude/hooks/guard.py` and its tests by a reviewed change. It is an agent PR of its own task that needs ALL of: `tools/runner/test_guard_dangerous.py` and `tools/runner/test_guard.py` green, the change made on Opus with
effort high, and an independent Opus review with effort high. Edit the file with the edit tool. Dropping or weakening a row of the dangerous-commands test, or a refused row (`BLOCK`, `BYPASS`) of `test_guard.py`, is not covered: that goes to the owner. So do the settings, permissions and the other hooks.
A refusal by the guard stays final: changing the guard is never a way round a block of the task at hand. The merge code still asks the owner for the merge OK of a `.claude/hooks` file (lists below).

'''

# file -> [(the text expected exactly once, the text that takes its place)]
_IMPORT = "import json, os, re, shlex, subprocess, sys, tempfile\nfrom pathlib import Path\n"
_MERGE = 'INLINE_BAD = [(re.compile(r"\\bpr\\W+merge\\b"), "gh pr merge"),\n'
_FORCE = '              (re.compile(r"\\bpush\\b[^\\n]{0,80}?(?:--force|--mirror|\\s-f\\b)"), "forced or mass push")]\n'
_WRITES = r'''WRITES = r"(?<!stdout)\.write|write_text|write_bytes|writeFile|appendFile|unlink|\.remove\b|\bremove\s*[(;]|\brename|os\.replace|rmtree|rmSync|truncate|,\s*['\"][rwax]?b?[wax+]b?\+?['\"]"          # #5449: how an inline script writes or deletes a file
'''
_INLINE = _FORCE[:-2] + r""",
              # #5449: the same steps the guard refuses as typed, inside an inline script
              (re.compile(r"\bpush\b[^\n]{0,80}?\bheads/(?:main|master)(?![\w/.-])"), "push to the protected branch"),
              (re.compile(r"\bgit\b[^\n]{0,60}?\bpush\b[^\n]{0,80}?(?:--no-verify|[\s'\"]\+\w)"), "push without its hooks (--no-verify) or forced (+refspec)"),
              (re.compile(r"core\.hookspath(?!\W{1,5}\.?githooks\b)", re.I), "changing the git hooks path (the pre-push hook is a guard)"),
              (re.compile(r"\bgit\b[^\n]{0,60}?\bpush\b[^\n\]]{0,80}?['\"]-f\b"), "forced or mass push"),
              (re.compile(rf"^(?=.*(?:\.claude/(?:hooks|settings)|\.githooks/|claude-lane-a)).*(?:{WRITES}|\bcopy|\bmove\b|symlink|chmod|\b(?:rm|mv|cp|tee|ln|dd|install|shred|rsync|patch|chown|rmdir|sed -i)\s)", re.M),
               "changing the settings, the hooks or the lane A mark"),
              (re.compile(rf"(?s)^(?=.*(?:\.claude/settings|claude-lane-a)).*(?:{WRITES})"), "changing the settings or the lane A mark")]          # the name may stand on another line, in a variable
SHELL_WORDS = {"if", "then", "elif", "else", "while", "until", "do", "!", "{", "coproc"}          # #5449: the command stands after them
"""
_STRIP = "    while tok and ASSIGN.fullmatch(tok[0]):\n"
_WRAPPED = "        for j in range(1, len(tok)):\n            if known(tok[j]):\n"
_BASE = 'def base(t): return re.sub(r"\\.exe$"'
_DEPTH = '    if depth > 4: return "commands nested too deep for the guard to read"\n'
_EXPANDED = r'''    expanded = re.sub(r"\$\(|<\(|>\(|[()`]", ";", cmd)          # a `$(...)`, a subshell, a process substitution, backticks: their inside is a command too
    for text in dict.fromkeys((cmd, expanded)):
'''
_TEXTS = r'''    if any(len(rx.findall(cmd)) > MANY for rx in CONTINUED): return "too many continued lines for the guard to read"
    texts = [cmd] + [drop_lane_push(t if depth else drop_comment_post(t)) for t in joined(cmd)]          # #5494
    expanded = [re.sub(r"\$\(|<\(|>\(|[()`]", ";", t) for t in texts]          # a `$(...)`, a subshell, a process substitution, backticks: their inside is a command too
    for text in dict.fromkeys(texts + expanded):
'''
_MAIN = "    why = check(cmd)\n"
_MAIN_SAFE = """    try: why = check(cmd)
    except Exception as e: why = f"the guard could not read this command ({type(e).__name__})"          # #5449: any other exit code than 2 would let it run
"""
_AREA = "## The merge system goes to the Opus approver (#4806, owner 19 Dec 2026)\n"
_OWN, _OWN_NEW = "other tool, editing the guard); stop that step and report STUCK.", " A reviewed change of the guard is a task of its own (`owner-only-areas.md`)."
_LISTS = "bad = [c for c in BYPASS if not G.check(c, branch=lane)]; assert not bad"
EDITS = {
    GUARD: [(_IMPORT, "import ast, " + _IMPORT[len("import "):]),
            (_MERGE, _WRITES + 'INLINE_BAD = [(re.compile(r"\\bpr(?!(?<=\\{pr)\\}[ \\t]*[(;]merge-OK[);])\\W+merge\\b"), "gh pr merge"),   # #5135: `{pr} (merge-OK)` is the owner gate\'s message\n'),
            (_BASE, BLOCK.lstrip("\n") + _BASE),
            (_DEPTH, _DEPTH + "    if not depth: cmd = drop_lane_push(drop_comment_post(drop_data_heredoc(cmd)))          # #5449: only on the command as it was typed\n"),
            (_FORCE, _INLINE),
            (_STRIP, _STRIP.replace("ASSIGN.fullmatch(tok[0])", "(tok[0] in SHELL_WORDS or ASSIGN.fullmatch(tok[0]))")),
            (_WRAPPED, "        first = {base(t): j for j, t in reversed(list(enumerate(tok)))}\n" + _WRAPPED.replace("known(tok[j])",
             "known(tok[j]) and base(tok[j]) not in WRAPPERS or base(tok[j]) in MUTATORS | {\"sed\"} and first[base(tok[j])] == j")),   # a wrapper in a wrapper: this loop sees the rest anyway
            (_EXPANDED, _TEXTS),
            (_MAIN, _MAIN_SAFE)],
    GUARD_TEST: [(_LISTS, ROWS + _LISTS)],
    DANGER_TEST: DANGEROUS,          # a new file
    AREAS: [(_AREA, RULE + _AREA)],
    SHEET: [(_OWN, _OWN + _OWN_NEW)],
}

def plan(files):
    """files: {path: text or None} -> ('done', None), ('change', {path: new text}) or (why it is not as expected, None)."""
    if all(files.get(f) and (files[f] == ed if isinstance(ed, str) else all(new in files[f] for _, new in ed)) for f, ed in EDITS.items()): return "done", None
    out = {}
    for f, ed in EDITS.items():
        text = files.get(f)
        if isinstance(ed, str):               # a new file
            if text is not None: return f"{f} is already there", None
            out[f] = ed; continue
        if not text: return f"{f} is missing", None
        for old, new in ed:
            if new in text or text.count(old) != 1: return f"{f} is not as expected near: {old.strip().splitlines()[0][:70]}", None
            text = text.replace(old, new)
        out[f] = text
    return "change", out

def git(root, *a):
    p = subprocess.run(["git", *a], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout or "", (p.stderr or "").strip()[:300]

def default_pr(root, branch):
    return subprocess.run([sys.executable, "tools/file.py", "pr", "--wait", "--path", GUARD, "--head", branch, "--title", TITLE, "--body", BODY], cwd=root).returncode

def main(check=False, root=None, tmp=None, open_pr=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = Path(root or Path(__file__).resolve().parents[2])   # #4100: the repo root from this file, not the current folder
    if check: print("CHECK (dry run): reads the local copy of origin/main (no fetch).")
    else:
        rc, _, err = git(root, "fetch", "-q", "origin", "main")
        if rc: print(f"Cannot fetch main from GitHub: {err}. Nothing changed."); return 1
    shown = {f: git(root, "show", f"origin/main:{f}") for f in EDITS}
    files = {f: r[1] if r[0] == 0 else None for f, r in shown.items()}
    status, new = plan(files)
    if status == "done": print("The guard fixes are already on main. Nothing changed."); return 0
    if status != "change": print(f"Not as expected on main: {status}. Nothing changed."); return 1
    if git(root, "rev-parse", "--verify", "-q", "refs/heads/" + BRANCH)[0] == 0 or git(root, "ls-remote", "--exit-code", "--heads", "origin", BRANCH)[0] != 2:
        print(f"The branch {BRANCH} already exists (an earlier run?), or GitHub did not answer: look for its PR. Nothing changed."); return 1
    if check:
        print(f"CHECK: would back up the files outside the repo, change {', '.join(EDITS)} on the new branch {BRANCH} in a temporary worktree, commit, push and open one PR. Nothing changed."); return 0
    tmp = Path(tmp or tempfile.mkdtemp(prefix="owner-5449-")); tmp.mkdir(parents=True, exist_ok=True)
    for f, text in files.items():
        if text is not None: (tmp / Path(f).name).write_text(text, encoding="utf-8", newline="\n")
    print(f"Backup of the files as they are on main: {tmp}")
    wt, undo = tmp / "wt", f"Undo: git branch -D {BRANCH}"
    rc, _, err = git(root, "worktree", "add", "-q", "--no-track", "-b", BRANCH, str(wt), "origin/main")
    if rc: print(f"Cannot make the temporary worktree: {err}. {undo} (if it was made)."); return 2
    try:
        for f, text in new.items(): (wt / f).write_text(text, encoding="utf-8", newline="\n")
        for step in (("add", *EDITS), ("commit", "-q", "-m", TITLE), ("push", "-q", "-u", "origin", BRANCH)):
            rc, _, err = git(wt, *step)
            if rc: print(f"git {step[0]} failed: {err}\n{undo}" + (f" and git push origin --delete {BRANCH}" if step[0] == "push" else "")); return 2
    finally: git(root, "worktree", "remove", "--force", str(wt))
    if (open_pr or default_pr)(root, BRANCH):
        print(f"The branch {BRANCH} is pushed, but the PR did not open. Open it on GitHub. {undo} and git push origin --delete {BRANCH}"); return 2
    print(f"Done: one PR is open from {BRANCH}. The guard changes only when you merge it.\n{undo} and git push origin --delete {BRANCH} (after the merge: revert it).")
    return 0

def undo(root=None):
    """Deletes the branch this script made, here and on GitHub (GitHub then closes its PR). -> 0 done, 1 nothing changed (a reason is printed), 2 stopped half-way."""
    root, here, there = Path(root or Path(__file__).resolve().parents[2]), "refs/heads/" + BRANCH, "refs/undo/5449"
    rc, _, err = git(root, "fetch", "-q", "origin", "main")
    if rc: print(f"Cannot fetch main from GitHub: {err}. Nothing changed."); return 1
    if git(root, "show", f"origin/main:{DANGER_TEST}")[0] == 0: print("The PR is merged: revert it on GitHub (the Revert button of the PR). Nothing changed."); return 1
    git(root, "update-ref", "-d", there)          # left by a run that was cut off
    on_hub = git(root, "ls-remote", "--exit-code", "--heads", "origin", here)[0]
    if on_hub not in (0, 2) or (on_hub == 0 and git(root, "fetch", "-q", "origin", f"{here}:{there}")[0]): print("GitHub did not answer. Nothing changed."); return 1
    tips = ([there] if on_hub == 0 else []) + ([here] if git(root, "rev-parse", "--verify", "-q", here)[0] == 0 else [])
    try:
        if not tips: print(f"There is no branch {BRANCH}. Nothing changed."); return 1
        for t in tips:      # exactly one commit on top of main, and in it exactly what this script writes
            before = {f: (lambda x: x[1] if x[0] == 0 else None)(git(root, "show", f"{t}~1:{f}")) for f in EDITS}
            made = plan(before)[1] or {}
            if (len(git(root, "log", "--format=%s", f"origin/main..{t}")[1].splitlines()) != 1 or not made or set(git(root, "diff", "--name-only", f"{t}~1", t)[1].split()) != set(made)
                    or any(git(root, "show", f"{t}:{f}")[1] != text for f, text in made.items())):
                print(f"{BRANCH} holds more than this script made. Nothing changed."); return 1
        if on_hub == 0:
            rc, _, err = git(root, "push", "-q", "origin", "--delete", BRANCH)
            if rc: print(f"Cannot delete the branch on GitHub: {err}. Nothing changed."); return 1
        if here in tips:
            rc, _, err = git(root, "branch", "-q", "-D", BRANCH)
            if rc: print(f"Deleted on GitHub, but not here: {err}. By hand: git branch -D {BRANCH}"); return 2
    finally: git(root, "update-ref", "-d", there)
    print(f"Undone: the branch {BRANCH} is deleted, and GitHub closes its PR. To make it again, run the script again."); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--undo", action="store_true", help="before the merge: delete the branch this script made (closes its PR)")
    a = ap.parse_args(argv)
    if a.check and a.undo: ap.error("--check and --undo do not go together")
    return a

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file; #4113: a held script refuses
    except ModuleNotFoundError: pass
    args = parse(sys.argv[1:])
    sys.exit(undo() if args.undo else main(check=args.check))
