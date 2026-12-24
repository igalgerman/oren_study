#!/usr/bin/env python3
"""#5633 owner script (agents never run it: it changes the command guard). Run it AFTER the PR of the #5449 script is merged.
A worker's source-editing heredoc that only quotes merge words is refused, because the #5449 rule reads only file names written out at the call. This lets through, too:
  - a file name kept in a variable that only ever holds written-out names of the same safe kind (p = 'tools/x.py'; open(p)), and `with open(p) as f:`;
  - the script's own plain functions at the top level (def r(a, b): ... s.replace(a, b)), with no decorator.
Everything inside them is read by the same rules as before. Anything else, a real merge command included, is refused as today.
What changes: .claude/hooks/guard.py (its test rows go into tools/runner/test_guard.py).
It never touches your working copy: it takes both files from origin/main and works in a temporary git worktree on the branch owner/5633-guard-edit-scripts, commits, pushes and opens the PR.
The guard changes only when you merge that PR.
Backup first: both files as they are on main, OUTSIDE the repo (your temp folder; the path is printed).
Changes NOTHING when: main already has the fix, main has not the #5449 fixes yet, a file is not as expected, or that branch already exists.
Undo: before the merge, close the PR (the branch delete command is printed); after the merge, revert its commit.
Run from any folder: python3 tools/owner_scripts/5633_guard_edit_scripts.py   (--check only prints what it would do; any other flag stops with exit 2)"""
import argparse, subprocess, sys, tempfile
from pathlib import Path

GUARD, GUARD_TEST = ".claude/hooks/guard.py", "tools/runner/test_guard.py"
BRANCH = "owner/5633-guard-edit-scripts"
TITLE = "Command guard: a source-editing script that only quotes merge words passes, by the owner's script (#5633)"
BODY = ("Opened by the owner's run of `tools/owner_scripts/5633_guard_edit_scripts.py` (#5633). It builds on the #5449 fixes.\n\n"
        "Test: `tools/runner/test_guard.py` (CI). Undo: close this PR, or revert it after the merge.\n\nRefs #5633")

# ---------- the new guard code ----------
HELPERS = r'''def safe_path(node):
    """#5449/#5633: a file name written out, inside the current folder, that python would not import by itself."""
    if not (isinstance(node, ast.Constant) and isinstance(node.value, str) and PY_PATH.fullmatch(node.value)): return False
    first = node.value.split("/")[0].split(".")[0].lower()
    return bool(PY_MODULES) and first not in PY_MODULES and not first.startswith("_")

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

'''

# ---------- its test rows (they join the lists of test_guard.py, after the #5449 ones) ----------
ROWS = r'''# ---------- #5633: a source-editing script with a path variable and its own function passes; a real merge stays refused ----------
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
'''

# file -> [(the text expected exactly once, the text that takes its place)]
_NODES = 'Tuple List Dict Subscript Slice").split()'
_HEAD = "def only_edits_files(src):\n"
_WALK = "    for n in ast.walk(tree):\n        if type(n).__name__ not in PY_NODES: return False\n"
_CALL = "if isinstance(n.func, ast.Name) and name not in PY_CALLS or not name: return False"
_ARGS = ('                if not n.args or not all(isinstance(a, ast.Constant) and isinstance(a.value, str) for a in n.args): return False\n'
         '                if len(n.args) > (2 if name == "open" else 1) or not PY_PATH.fullmatch(n.args[0].value): return False\n'
         '                first = n.args[0].value.split("/")[0].split(".")[0].lower()\n'
         '                if not PY_MODULES or first in PY_MODULES or first.startswith("_"): return False       # python may import this file by itself (traceback.py when the script fails)\n')
_NEW_ARGS = ('                if not n.args or len(n.args) > (2 if name == "open" else 1): return False\n'
             '                path, mode = n.args[0], n.args[1:]\n'
             '                if not (safe_path(path) or isinstance(path, ast.Name) and path.id in paths): return False   # safe_path: python may import other files by itself\n'
             '                if not all(isinstance(a, ast.Constant) and isinstance(a.value, str) for a in mode): return False\n')
_LISTS = "bad = [c for c in BYPASS if not G.check(c, branch=lane)]; assert not bad"
EDITS = {
    GUARD: [(_NODES, _NODES.replace('Slice")', 'Slice With withitem FunctionDef arguments arg Global Return")')),
            (_HEAD, HELPERS + _HEAD),
            (_WALK, "    names = script_names(tree)\n    if names is None: return False\n    paths, funcs = names\n" + _WALK),
            (_CALL, _CALL.replace("PY_CALLS or", "PY_CALLS | funcs or")),
            (_ARGS, _NEW_ARGS)],
    GUARD_TEST: [(_LISTS, ROWS + _LISTS)],
}

def plan(files):
    """files: {path: text or None} -> ('done', None), ('change', {path: new text}) or (why it is not as expected, None)."""
    if all(files.get(f) and all(new in files[f] for _, new in ed) for f, ed in EDITS.items()): return "done", None
    if files.get(GUARD) and _HEAD not in files[GUARD]: return "the #5449 fixes are not on main: first run tools/owner_scripts/5449_guard_fixes.py and merge its PR", None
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
    if status == "done": print("The guard fix is already on main. Nothing changed."); return 0
    if status != "change": print(f"Not as expected on main: {status}. Nothing changed."); return 1
    if git(root, "rev-parse", "--verify", "-q", "refs/heads/" + BRANCH)[0] == 0 or git(root, "ls-remote", "--exit-code", "--heads", "origin", BRANCH)[0] != 2:
        print(f"The branch {BRANCH} already exists (an earlier run?), or GitHub did not answer: look for its PR. Nothing changed."); return 1
    if check:
        print(f"CHECK: would back up {' and '.join(EDITS)} outside the repo, change them on the new branch {BRANCH} in a temporary worktree, commit, push and open one PR. Nothing changed."); return 0
    tmp = Path(tmp or tempfile.mkdtemp(prefix="owner-5633-")); tmp.mkdir(parents=True, exist_ok=True)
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
