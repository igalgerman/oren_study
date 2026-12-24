#!/usr/bin/env python3
"""#5449 owner script (owner yes, 23 Dec; agents never run it: it changes the command guard): brings the guard fixes of PR 5400 (#5076, #5118, #5135, #5175, the guard part of #5311)
to GitHub as ONE PR, without the two holes the PR 5400 review found. #5397 is not in it.
What changes in .claude/hooks/guard.py (its test rows go into tools/runner/test_guard.py):
  - a quoted heredoc that is only data (a .md/.txt file, the text of a PR, issue or commit, a python script that can only edit files it names) is not read as commands;
  - a plain push of a lane/ or claude/ branch, written out, no longer makes a LATER command of the same line look like a forced or protected push;
  - the owner gate message `{pr} (merge-OK)` is not a merge.
  Both exceptions hold only for text the guard can read word by word from its start; on any doubt it reads everything, as today. The push patterns themselves do not change.
It never touches your working copy: it takes both files from origin/main and works in a temporary git worktree on the branch owner/5449-guard-fixes, commits, pushes and opens the PR.
The guard changes only when you merge that PR.
Backup first: both files as they are on main, OUTSIDE the repo (your temp folder; the path is printed).
Changes NOTHING when: main already has the fixes, a file is not as expected, or that branch already exists.
Undo: before the merge, close the PR (the branch delete command is printed); after the merge, revert its commit.
Run from any folder: python3 tools/owner_scripts/5449_guard_fixes.py   (--check only prints what it would do; any other flag stops with exit 2)"""
import argparse, subprocess, sys, tempfile
from pathlib import Path

GUARD, GUARD_TEST = ".claude/hooks/guard.py", "tools/runner/test_guard.py"
BRANCH = "owner/5449-guard-fixes"
TITLE = "Command guard: five false stops fixed, by the owner's script (#5449)"
BODY = ("Opened by the owner's run of `tools/owner_scripts/5449_guard_fixes.py` (#5449). It replaces PR 5400: the same five false stops, without the two holes its review found.\n\n"
        "Test: `tools/runner/test_guard.py` (CI). Undo: close this PR, or revert it after the merge.\n\n"
        "Fixes #5076\nFixes #5118\nFixes #5135\nFixes #5175\nRefs #5311")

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

DATA_HEREDOC = re.compile(r"<<[ \t]*(['\"])(\w+)\1([^\n]*)\n")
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
            "Eq NotEq In NotIn Lt Gt LtE GtE BoolOp And Or UnaryOp Not USub Tuple List Dict Subscript Slice").split()
PY_CALLS = {"Path", "open", "print", "len", "str"}
PY_ATTRS = {"Path", "read_text", "write_text", "read", "write", "replace", "sub", "search", "split", "splitlines", "join", "strip", "count", "startswith", "endswith", "append", "loads", "dumps"}
PY_KEYS = {"encoding", "newline", "count", "indent", "ensure_ascii"}
PY_PATH = re.compile(r"[\w-][\w.-]*(?:/[\w-][\w.-]*)*")                                       # inside the current folder, no part that starts with a dot (.git, .claude, .githooks)
PY_MODULES = getattr(sys, "stdlib_module_names", None)                                       # python looks for these in the current folder first (json.py, re.py, pathlib.py, traceback.py)

def only_edits_files(src):
    """A python script made only of the known pieces above, which can do no more than read and write files whose names are written out in it."""
    if re.search(r"[\r\0]|^[ \t\f]*#.*coding[:=]", src, re.M): return False                      # python could read another text than the one checked here
    try: tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError, MemoryError): return False
    top = 0
    while top < len(tree.body) and isinstance(tree.body[top], (ast.Import, ast.ImportFrom)): top += 1
    if any(isinstance(n, (ast.Import, ast.ImportFrom)) for x in tree.body[top:] for n in ast.walk(x)): return False   # an import after a write could run the written file
    for n in ast.walk(tree):
        if type(n).__name__ not in PY_NODES: return False
        if isinstance(n, ast.Import) and any(a.name not in ("pathlib", "re", "json") or a.asname for a in n.names): return False
        if isinstance(n, ast.ImportFrom) and (n.module != "pathlib" or n.level or [(a.name, a.asname) for a in n.names] != [("Path", None)]): return False
        if isinstance(n, ast.Name) and (n.id.startswith("__") or (isinstance(n.ctx, ast.Store) and n.id in PY_CALLS | {"re", "json", "pathlib"})): return False
        if isinstance(n, ast.Attribute) and (n.attr not in PY_ATTRS or not isinstance(n.ctx, ast.Load)): return False
        if isinstance(n, ast.keyword) and n.arg not in PY_KEYS: return False
        if isinstance(n, ast.Call):
            name = n.func.id if isinstance(n.func, ast.Name) else n.func.attr if isinstance(n.func, ast.Attribute) else ""
            if isinstance(n.func, ast.Name) and name not in PY_CALLS or not name: return False
            if name == "replace" and len(n.args) < 2: return False                                   # Path.replace(target) moves a file
            if name in ("Path", "open"):
                if not n.args or not all(isinstance(a, ast.Constant) and isinstance(a.value, str) for a in n.args): return False
                if len(n.args) > (2 if name == "open" else 1) or not PY_PATH.fullmatch(n.args[0].value): return False
                first = n.args[0].value.split("/")[0].split(".")[0].lower()
                if not PY_MODULES or first in PY_MODULES or first.startswith("_"): return False       # python may import this file by itself (traceback.py when the script fails)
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
    elif last == "cat": ok = TO_DOC.fullmatch((redirect[0] if redirect else "") + tail)
    elif tail.strip(): ok = False                                                                    # something else reads it on that line
    elif PY_STDIN.fullmatch(last): ok = not after.strip() and only_edits_files("\n".join(body))
    else: ok = BODY_FILE.fullmatch(last)
    then, rest = plain_commands(follow)
    if not ok or rest or any(s == "|" or (squeeze(c) and (moved or not AFTER_OK.fullmatch(squeeze(c)))) for c, s in then): return cmd
    return cmd[:m.start()] + tail + after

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
'''

# file -> [(the text expected exactly once, the text that takes its place)]
_IMPORT = "import json, os, re, shlex, subprocess, sys, tempfile\nfrom pathlib import Path\n"
_MERGE = 'INLINE_BAD = [(re.compile(r"\\bpr\\W+merge\\b"), "gh pr merge"),\n'
_BASE = 'def base(t): return re.sub(r"\\.exe$"'
_DEPTH = '    if depth > 4: return "commands nested too deep for the guard to read"\n'
_LISTS = "bad = [c for c in BYPASS if not G.check(c, branch=lane)]; assert not bad"
EDITS = {
    GUARD: [(_IMPORT, "import ast, " + _IMPORT[len("import "):]),
            (_MERGE, 'INLINE_BAD = [(re.compile(r"\\bpr(?!(?<=\\{pr)\\}[ \\t]*[(;]merge-OK[);])\\W+merge\\b"), "gh pr merge"),   # #5135: `{pr} (merge-OK)` is the owner gate\'s message\n'),
            (_BASE, BLOCK.lstrip("\n") + _BASE),
            (_DEPTH, _DEPTH + "    if not depth: cmd = drop_lane_push(drop_data_heredoc(cmd))          # #5449: only on the command as it was typed\n")],
    GUARD_TEST: [(_LISTS, ROWS + _LISTS)],
}

def plan(files):
    """files: {path: text or None} -> ('done', None), ('change', {path: new text}) or (why it is not as expected, None)."""
    if all(files.get(f) and all(new in files[f] for _, new in ed) for f, ed in EDITS.items()): return "done", None
    out = {}
    for f, ed in EDITS.items():
        text = files.get(f)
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
        print(f"CHECK: would back up {' and '.join(EDITS)} outside the repo, change them on the new branch {BRANCH} in a temporary worktree, commit, push and open one PR. Nothing changed."); return 0
    tmp = Path(tmp or tempfile.mkdtemp(prefix="owner-5449-")); tmp.mkdir(parents=True, exist_ok=True)
    for f, text in files.items(): (tmp / Path(f).name).write_text(text, encoding="utf-8", newline="\n")
    print(f"Backup of both files as they are on main: {tmp}")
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

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file; #4113: a held script refuses
    except ModuleNotFoundError: pass
    sys.exit(main(check=parse(sys.argv[1:]).check))
