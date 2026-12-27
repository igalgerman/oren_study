#!/usr/bin/env python3
"""#5370 owner script (agents never run it: it changes the command guard): brings ONE guard fix to GitHub as ONE PR, for #5370, #5397, #5499 and what was left of #5311.
What changes in .claude/hooks/guard.py (its test rows go into tools/runner/test_guard.py): the text of a file is no longer read as commands in these cases.
  Passes now, was refused:
  - a python step that only edits files may also write a note or a test in the scratch folder, and `git add`, a written-out `gh` comment / issue / PR call or the run of a repo python file may follow
    it. When a python file is run, the text that was written is still judged first, as a script and as commands.
  - the same may follow a document or a test file (tools/test_*.py, tools/runner/test_*.py) written with `cat`. In a test file that is run, comments and a keyword argument
    named like a protected setting are not read as commands.
  Clearer now: a refusal that comes only from the text `cat` writes into a source file says so, and names the Write tool.
  Real changes of the guard, its settings and the hooks, real pushes to main, forced pushes and merges stay refused; no old test row is dropped or changed.
It never touches your working copy: it takes the files from origin/main and works in a temporary git worktree on the branch owner/5370-guard-file-text, commits, pushes and opens the PR.
The guard changes only when that PR is merged. It needs the guard changes of #5888 and #5623 (both on main).
Backup first: the files as they are on main, OUTSIDE the repo (your temp folder; the path is printed).
Changes NOTHING when: main already has the fix, a file is not as expected, or that branch already exists.
Undo: before the merge, --undo deletes the branch this script made (that closes its PR), only if nobody added to it; after the merge, revert its commit.
Run from any folder: python3 tools/owner_scripts/5370_guard_file_text.py   (--check only prints what it would do; any other flag than --check and --undo stops with exit 2)"""
import argparse, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print

GUARD, GUARD_TEST = ".claude/hooks/guard.py", "tools/runner/test_guard.py"
BRANCH = "owner/5370-guard-file-text"
TITLE = "Command guard: the text of a file is not read as commands, by the owner's script (#5370)"
BODY = ("Opened by the owner's run of `tools/owner_scripts/5370_guard_file_text.py` (#5370, #5397, #5499, #5311).\n\n"
        "- Passes now: writing or editing a source file, a test or a note whose text only names a guarded step, also when a `gh` call, `git add` or a test run follows.\n"
        "- Text that is run in the same command is still judged first. Real changes of the guard, its settings and the hooks stay refused.\n"
        "- New rows in the guard test; no row is dropped or changed.\n\n"
        "Test: `tools/runner/test_guard.py` and `tools/runner/test_guard_dangerous.py` (CI). Undo: close this PR, or revert it after the merge.\n\n"
        "Refs #5370")

# ---------- the new guard code ----------
CODE = r'''# ---------- #5370: what may follow a heredoc that is only data. Nothing here can run a shell on the text ----------
import io, tokenize          # used only in this part
TEST_FILE = re.compile(r"[ \t]*>>?[ \t]*tools/(?:runner/)?test_\w+\.py[ \t]*")
# a gh call that only posts text: `pr create` names its branch, so gh pushes nothing itself
GH_POST = re.compile(rf"gh (?:(?:pr|issue) (?:comment|edit)|issue create|pr create(?= .*--head[ =])|api(?: (?:-X|--method) POST)? /?repos/[\w.-]+/[\w.-]+/(?:pulls|issues(?:/\d+/comments)?))(?: {WORD})*")
RUN_PY = re.compile(r"python3? (?:-B )?(?:tools|oren2)(?:/[\w-][\w.-]*)+\.py(?: --?[\w-]+(?:=[\w./-]+)?| \d+)*")          # no other words: a script may run its arguments (tools/runner/quiet.py)
SHOWN = re.compile(r"(?:(?:[ \t]+2>&1)?[ \t]*\|[ \t]*(?:tail|head)(?:[ \t]+-(?:n[ \t]*)?\d+)?|[ \t]+2>&1)[ \t]*(?=\Z|&&|\|\||[;\n])")          # `2>&1 | tail -3` only shortens what is shown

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

'''

# ---------- its test rows ----------
ROWS = r'''# ---------- #5370: the text of a file is not a command (#5397, #5499, #5311), and what stays refused next to it ----------
_Q = "'" * 3
_cat = lambda name, body, then="": f"cat > {name} <<'EOF'\n{body}\nEOF{then}"
_NOTE, _SCRATCH = "'the guard reads .claude/hooks/guard.py and .claude/settings.json line by line'", "/tmp/claude-0/-home-user-repo/1/scratchpad/"
_PATCH = _PY % f"from pathlib import Path\npatch = {_NOTE}\nPath('{_SCRATCH}note.md').write_text(patch)"          # a variable named like a file tool
_RUN, _POST = "\npython3 tools/runner/test_x.py", "\ngh pr create --draft --base main --head lane/1 --title t --body-file /tmp/b.md"
# #5311 / #5299: runner source whose text names Claude's settings paths
_OWNER_ONLY = _PY % ("from pathlib import Path\np = Path('tools/runner/approver.py')\ns = p.read_text(encoding='utf-8')\nold = 'OWNER_ONLY = ()'\nassert s.count(old) == 1\n"
                     "s = s.replace(old, 'OWNER_ONLY = (\".claude/settings.json\", \".claude/settings.local.json\", \".claude/hooks/\", \".githooks/\")')\np.write_text(s, encoding='utf-8')")
_AUTO = _PY % "from pathlib import Path\np = Path('tools/runner/pr_read.py')\np.write_text(p.read_text().replace('a', 'gh pr view 5 --json auto_merge'))"
_KEYWORD = "import os, subprocess\nsubprocess.run(['x'], env=dict(os.environ,\n    CLAUDE_PROJECT_DIR=str(1),\n    LANE_A_MARKS='/x'))"
_NAMED = "A push is refused here:\ngit push origin main\ngh pr merge 5\nrm .claude/settings.json"
_TEST_NAMED = "DOC = \"\"\"\n" + _NAMED + "\n\"\"\""
OK_STILL += [
    # #5370
    _PATCH, "cd /x && " + _PATCH, _PATCH.replace("patch", "install"), _PATCH.replace("/tmp/claude-0", "C:/Users/x/Temp/claude"), _PATCH.replace("note.md", "test_note.py"),
    _PY % f"patch = {_NOTE}\nwith open('{_SCRATCH}note.txt', 'w') as f:\n    f.write(patch)",
    # #5311: the edit, and the edit with the test run, `git add` or a gh call after it
] + [c + then for c in (_OWNER_ONLY, "cd /x && " + _OWNER_ONLY) for then in (
    _RUN, _RUN + " 2>&1 | tail -3", _RUN + "\npython3 tools/run_tool_tests.py --fast 2>&1", "\ngh pr comment 5 --body 'the list is in'")] + [
    _OWNER_ONLY + "\ngit add tools/runner/approver.py", _EDIT + "\ngit add tools/runner/test_x.py", _EDIT + _POST,
    # #5397: a protected name as a keyword argument of a test file, written and then run
    _cat("tools/runner/test_x.py", _KEYWORD), _cat("tools/runner/test_x.py", _KEYWORD, _RUN), "cd /x && " + _cat("tools/test_x.py", _KEYWORD, "\npython3 tools/test_x.py 2>&1 | tail -2"),
    # #5499: a PR body or a comment, then the call that posts it
    _cat("/tmp/b.md", _NAMED, _POST), "cd /x && " + _cat("/tmp/b.md", _NAMED, _POST), _cat("/tmp/b.md", _NAMED, "\ngh issue comment 5 --body-file /tmp/b.md"),
    _cat("/tmp/b.md", _NAMED, "\ngh api -X POST repos/a/b/pulls -f title=t -f head=lane/1 -f base=main -F body=@/tmp/b.md"), _cat("/tmp/b.md", _NAMED, "\ngh api repos/a/b/issues/5/comments -F body=@/tmp/b.md 2>&1 | tail -1"),
    # #5499 / #5311: a test file, also one that is run and names the step only in a comment
    _cat("tools/test_x.py", _TEST_NAMED, _POST), _cat("tools/runner/test_x.py", "# before the push: merge main\nprint(1)", _RUN), _cat("tools/runner/test_x.py", "x = 1  # git push origin main\nprint(x)", _RUN + " 2>&1 | tail -3"),
    # #5397: an edit whose text names the automatic-merging field, then a gh call; an edit written as bytes that only names a guarded file, then the test run
    _AUTO + "\ngh pr comment 5 --body 'the field is read'", _PY % f"open('tools/runner/test_x.py', 'wb').write(b{_NOTE})" + _RUN,
]
# #5397 / #5499: these pass alone before this change too, and must keep passing: that edit, and a search for the merge command
_ALONE = [_AUTO, "cd /x && " + _AUTO, "grep -rn 'gh pr merge' tools/runner", "grep -rnE \"gh pr merge|auto_merge\" tools docs | head -5"]
OK_STILL += _ALONE
BYPASS += [f"{c} && gh pr merge 5" for c in _ALONE[2:]] + [_AUTO + then for then in ("\ngh pr merge 5 --auto", "\ngh api graphql -f query='mutation { enablePullRequestAutoMerge }'")]
_REAL = ("git push origin main", "git push --force origin lane/1", "gh pr merge 5", "gh api -X PUT repos/a/b/pulls/5/merge", "rm .claude/settings.json", "cp x .claude/hooks/guard.py", "mv x .githooks/pre-push",
         "echo '{}' > .claude/settings.json", "sed -i s/a/b/ .claude/hooks/guard.py", "export CLAUDE_PROJECT_DIR=/x", "LANE_A_MARKS=/x claude")
BYPASS += [f"{c}{cut}{real}" for c in (_PATCH, _OWNER_ONLY, _OWNER_ONLY + _RUN, _cat("tools/runner/test_x.py", _KEYWORD), _cat("tools/runner/test_x.py", _KEYWORD, _RUN), _cat("/tmp/b.md", _NAMED), _cat("/tmp/b.md", _NAMED, _POST))
           for cut in ("\n", "\ntrue && ") for real in _REAL] + [f"{real} && {c}" for c in (_PATCH, _OWNER_ONLY, _cat("/tmp/b.md", _NAMED, _POST)) for real in _REAL]
# the text is run: by a shell, by python, through a script that runs its arguments, or on the same line
BYPASS += [_cat("tools/test_x.py", _TEST_NAMED, then) for then in ("\npython3 tools/test_x.py", "\nbash tools/test_x.py", "\n. tools/test_x.py", "\npython3 tools/runner/quiet.py bash tools/test_x.py", "\npython3 tools/x.py | bash",
                                                                  "\npython3 tools/test_x.py 2>&1 | tail -3", "\ngh pr checkout 5", "\npython3 tools/x.py $(bash tools/test_x.py)")]
BYPASS += [_cat("/tmp/b.md", _NAMED, then) for then in ("\nbash /tmp/b.md", _POST + "\nbash /tmp/b.md", _RUN, _POST + " | bash", "\n| bash", "\ngh pr create --title t --body-file /tmp/b.md", "\ngh api -X PUT repos/a/b/pulls/5/merge -F body=@/tmp/b.md")]
BYPASS += [_cat("tools/runner/test_x.py", body, _RUN) for body in (
    "import os\nos.system('git push origin main')", "import os\nx = '# a'; os.system('gh pr merge 5')  # a note", "import os\nos.system(" + _Q + "\n# a\nrm .claude/settings.json\n" + _Q + ")", "open('.claude/settings.json', 'w').write('{}')",
    # a real assignment or export of a protected name, also in a string of the file
    "import os\nos.system(" + _Q + "\nexport CLAUDE_PROJECT_DIR=/x\n" + _Q + ")", "S = " + _Q + "\nLANE_A_MARKS=/x claude\n" + _Q, "LANE_A_MARKS=/x claude",
)] + ["CLAUDE_PROJECT_DIR=/x python3 tools/x.py", "export CLAUDE_PROJECT_DIR=/x", "env LANE_A_MARKS=/x python3 tools/x.py"]
# an edit of a python file that is run afterwards: the new text does the step, also in pieces on one line
BYPASS += [_PY % f"from pathlib import Path\np = Path('tools/runner/test_x.py')\np.write_text(p.read_text().replace('a', {new}))" + _RUN for new in (
    "'gh pr merge 5'", "'gh pr ' + 'merge 5'", "'git push origin ' + 'main'", "f'gh pr merge {p}'", "\"open('.claude/settings.json', 'w').write('{}')\"", "\"os.system('rm .claude/hooks/guard.py')\"", _Q + "\nrm .claude/settings.json\n" + _Q)]
# the same text written as bytes: whole, in pieces, put in place of other bytes, and next to a plain string
BYPASS += [_PY % x + _RUN for x in (
    "open('tools/runner/test_x.py', 'wb').write(b'import os\\nos.system(\"gh pr merge 5\")\\n')", "with open('tools/runner/test_x.py', 'wb') as f:\n    f.write(b'git push origin main')",
    "open('tools/runner/test_x.py', 'ab').write(b'git push origin ' + b'main')",
    "s = open('tools/runner/test_x.py', 'rb').read()\nopen('tools/runner/test_x.py', 'wb').write(s.replace(b'a', b'gh pr merge 5'))",
    "open('tools/runner/test_x.py', 'wb').write(b\"open('.claude/settings.json', 'w').write('{}')\")", "open('tools/runner/test_x.py', 'wb').write(b" + _Q + "\nrm .claude/settings.json\n" + _Q + ")",
    "x = 'a note'; open('tools/runner/test_x.py', 'wb').write(b'gh pr merge 5')", "open('tools/runner/test_x.py', 'wb').write(b'gh pr merge 5 \\xff')")]
# a script that really changes the guard, its settings or the hooks, whatever its variables are called; and places that only look like the scratch folder
BYPASS += [_PY % x for x in (
    "patch = '.claude/hooks/guard.py'\nopen(patch, 'w').write('x')", "from pathlib import Path\npatch = Path('.claude/settings.json')\npatch.write_text('{}')", "from pathlib import Path\nPath('.claude/hooks/guard.py').write_text('')",
    "from pathlib import Path\nPath('.githooks/pre-push').write_text('')", "open('/tmp/claude-lane-a/x.md', 'w').write('x')", "open('.claude/settings/scratchpad/x.md', 'w').write('x')", "open('/x/.claude/settings/scratchpad/x.md', 'w').write('x')",
)] + [_PY % f"open('{name}', 'w').write('x')\n# git push origin main" for name in ("/tmp/apport.py", "/tmp/x/run.sh", "/tmp/x/json.py", "/tmp/../x/a.md", "/etc/x.md", "/tmp/.x.md", "/x/scratchpad/.git/x.md", "/tmp/x/pre-commit")]

'''
HINT_ROWS = r'''# #5499: a refusal of the text `cat` writes into a source file says so and names the Write tool; not when something runs the text, and not for a real step
for _c, _says in ((_cat("tools/x.py", _TEST_NAMED), True), ("cd /x\ncat <<'EOF' > docs/x.js\n" + _NAMED + "\nEOF\n", True), (_cat("tools/x.py", _TEST_NAMED, "\npython3 tools/x.py"), False), (_cat("tools/x.sh", _NAMED), False),
                  (_cat("tools/x.py", _TEST_NAMED, "\nbash tools/x.py"), False), (_cat("tools/x.py", _TEST_NAMED, "\ngit push origin main"), False), (_cat(".claude/hooks/guard.py", _NAMED), False), ("git push origin main", False)):
    _m = hook(_c); assert _m.returncode == 2 and ("use the Write tool" in _m.stderr) == ("the one exception" in _m.stderr) == _says and "RESULT: STUCK" in _m.stderr, (_c, _m.stderr)
'''

# file -> [(the text expected exactly once, the text that takes its place)]
_PATHS = r'PY_PATH = re.compile(r"(?:tools|docs|oren2)(?:/[\w-][\w.-]*)+|[\w-][\w.-]*\.(?:md|txt)")'
_DROP = "def drop_data_heredoc(cmd):\n"
_ENDS = 'if any(x.strip().startswith(end) or re.search(r"LANE_A_MARKS|CLAUDE_PROJECT_DIR", x) for x in body): return cmd   # `EOF)` can end it early in bash; #5397 is not decided\n'
_STDIN = 'elif PY_STDIN.fullmatch(last): ok = not after.strip() and only_edits_files("\\n".join(body))\n'
_THEN = ('    then, rest = plain_commands(follow)\n'
         '    if not ok or rest or any(s == "|" or (squeeze(c) and (moved or not AFTER_OK.fullmatch(squeeze(c)))) for c, s in then): return cmd\n')
_NEW_THEN = r'''    src = "\n".join(body)
    if last == "cat" and TEST_FILE.fullmatch(redirect[0] if redirect else tail): src = python_text(src)
    if not ok or re.search(r"LANE_A_MARKS|CLAUDE_PROJECT_DIR", src): return cmd
    if not harmless_after(follow, moved, written_text(src) if PY_STDIN.fullmatch(last) else src): return cmd
'''
_SAYS = "BLOCKED by the guard (#800): {why}. Ask the"
_NEW_AT, _HINT_AT = "# ---------- #5874: bash writes to the redirect before the marker", "# #5185: exercise the full worker chain"
EDITS = {
    GUARD: [(_DROP, CODE + _DROP),
            (_PATHS, _PATHS[:-2] + r'''|(?!.*(?:\.\./|\.claude/|\.githooks|claude-lane-a))(?:/tmp|(?:[A-Za-z]:)?(?:/[\w.~-]+)*/scratchpad)(?:/[\w-][\w.-]*)*/(?:[\w-][\w.-]*\.(?:md|txt)|test_\w+\.py)")'''),
            (_ENDS, 'if any(x.strip().startswith(end) for x in body): return cmd   # `EOF)` can end it early in bash\n'),
            (_STDIN, 'elif PY_STDIN.fullmatch(last): ok = only_edits_files("\\n".join(body))\n'),
            (_THEN, _NEW_THEN),
            (_SAYS, "BLOCKED by the guard (#800): {why}.{file_text_hint(cmd)} Ask the")],
    GUARD_TEST: [(_NEW_AT, ROWS + _NEW_AT), (_HINT_AT, HINT_ROWS + _HINT_AT)],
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

def on_main(root):
    shown = {f: git(root, "show", f"origin/main:{f}") for f in EDITS}
    return {f: r[1] if r[0] == 0 else None for f, r in shown.items()}

def default_pr(root, branch):
    return subprocess.run([sys.executable, "tools/file.py", "pr", "--wait", "--path", GUARD, "--head", branch, "--title", TITLE, "--body", BODY], cwd=root).returncode

def main(check=False, root=None, tmp=None, open_pr=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = Path(root or Path(__file__).resolve().parents[2])   # #4100: the repo root from this file, not the current folder
    if check: print("CHECK (dry run): reads the local copy of origin/main (no fetch).")
    else:
        rc, _, err = git(root, "fetch", "-q", "origin", "main")
        if rc: print(f"Cannot fetch main from GitHub: {err}. Nothing changed."); return 1
    files = on_main(root)
    status, new = plan(files)
    if status == "done": print("The guard fix is already on main. Nothing changed."); return 0
    if status != "change": print(f"Not as expected on main: {status}. Nothing changed."); return 1
    if git(root, "rev-parse", "--verify", "-q", "refs/heads/" + BRANCH)[0] == 0 or git(root, "ls-remote", "--exit-code", "--heads", "origin", BRANCH)[0] != 2:
        print(f"The branch {BRANCH} already exists (an earlier run?), or GitHub did not answer: look for its PR. Nothing changed."); return 1
    if check:
        print(f"CHECK: would back up the files outside the repo, change {', '.join(EDITS)} on the new branch {BRANCH} in a temporary worktree, commit, push and open one PR. Nothing changed."); return 0
    tmp = Path(tmp or tempfile.mkdtemp(prefix="owner-5370-")); tmp.mkdir(parents=True, exist_ok=True)
    for f, text in files.items(): (tmp / Path(f).name).write_text(text, encoding="utf-8", newline="\n")
    print(f"Backup of the files as they are on main: {tmp}")
    wt, undo = tmp / "wt", "Undo: " + _py.cmd("tools/owner_scripts/5370_guard_file_text.py --undo")
    empty = f"Undo: git branch -D {BRANCH}"          # before the commit: --undo deletes only a branch that holds the script's commit
    rc, _, err = git(root, "worktree", "add", "-q", "--no-track", "-b", BRANCH, str(wt), "origin/main")
    if rc: print(f"Cannot make the temporary worktree: {err}. {empty} (if it was made)."); return 2
    try:
        for f, text in new.items(): (wt / f).write_text(text, encoding="utf-8", newline="\n")
        for step in (("add", *EDITS), ("commit", "-q", "-m", TITLE), ("push", "-q", "-u", "origin", BRANCH)):
            rc, _, err = git(wt, *step)
            if rc: print(f"git {step[0]} failed: {err}\n{undo if step[0] == 'push' else empty}"); return 2
    finally: git(root, "worktree", "remove", "--force", str(wt))
    if (open_pr or default_pr)(root, BRANCH):
        print(f"The branch {BRANCH} is pushed, but the PR did not open. Open it on GitHub. {undo}"); return 2
    print(f"Done: one PR is open from {BRANCH}. The guard changes only when that PR is merged.\n{undo} (after the merge: revert it).")
    return 0

def undo(root=None):
    """Deletes the branch this script made, here and on GitHub (GitHub then closes its PR). -> 0 done, 1 nothing changed (a reason is printed), 2 stopped half-way."""
    root, here, there = Path(root or Path(__file__).resolve().parents[2]), "refs/heads/" + BRANCH, "refs/undo/5370"
    rc, _, err = git(root, "fetch", "-q", "origin", "main")
    if rc: print(f"Cannot fetch main from GitHub: {err}. Nothing changed."); return 1
    if plan(on_main(root))[0] == "done": print("The PR is merged: revert it on GitHub (the Revert button of the PR). Nothing changed."); return 1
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
