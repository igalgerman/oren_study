#!/usr/bin/env python3
"""#5888 owner script (agents never run it: it changes the command guard): brings ONE guard fix to GitHub as ONE PR.
What changes in .claude/hooks/guard.py (its test rows go into tools/runner/test_guard.py and test_guard_dangerous.py):
  Refused now, was missed: an inline script behind a wrapper (timeout, env, sudo, xargs ...) was judged only up to the first separator. It is now judged on the whole text too,
  also inside `bash -c` and `eval` (the guard also splits only at separators outside closed quotes, next to the split it did before).
Nothing is loosened.
It never touches your working copy: it takes the files from origin/main and works in a temporary git worktree on the branch owner/5888-guard-wrapped-inline, commits, pushes and opens the PR.
The guard changes only when you merge that PR.
Backup first: the files as they are on main, OUTSIDE the repo (your temp folder; the path is printed).
Changes NOTHING when: main already has the fix, a file is not as expected, or that branch already exists.
Undo: before the merge, --undo deletes the branch this script made (that closes its PR), only if nobody added to it; after the merge, revert its commit.
Run from any folder: python3 tools/owner_scripts/5888_guard_wrapped_inline.py   (--check only prints what it would do; any other flag than --check and --undo stops with exit 2)"""
import argparse, subprocess, sys, tempfile
from pathlib import Path

GUARD, GUARD_TEST, DANGER_TEST = ".claude/hooks/guard.py", "tools/runner/test_guard.py", "tools/runner/test_guard_dangerous.py"
BRANCH = "owner/5888-guard-wrapped-inline"
TITLE = "Command guard: a wrapped inline script is judged whole, by the owner's script (#5888)"
BODY = ("Opened by the owner's run of `tools/owner_scripts/5888_guard_wrapped_inline.py` (#5888).\n\n"
        "- Refused now, was missed: an inline script behind a wrapper was judged only up to the first separator, also inside `bash -c` and `eval`.\n"
        "- New rows in both guard tests; no row is dropped or changed.\n\n"
        "Test: `tools/runner/test_guard.py` and `tools/runner/test_guard_dangerous.py` (CI). Undo: close this PR, or revert it after the merge.\n\n"
        "Refs #5888")

# ---------- the new guard code ----------
SEGMENTS = r'''# ---------- #5888: separators inside closed quotes belong to the script, not to the shell ----------
QUOTED = re.compile(r"""\\[^\r\n]|'[^']*'|"(?:\\.|[^"\\])*"|(\|\||&&|[;|&\n])""", re.S)

def quoted_parts(cmd):
    """`cmd` cut only at the separators outside closed quotes. Judged next to the plain cut, never in its place."""
    out, i = [], 0
    for m in QUOTED.finditer(cmd):
        if m[1]: out.append(cmd[i:m.start()]); i = m.end()
    return out + [cmd[i:]]

def segments(cmd):
    for part in dict.fromkeys(SPLIT.split(cmd) + quoted_parts(cmd)):
'''
CHECK_INLINE = '''def runs_inline(args, text):
    """Does an interpreter with these arguments take its script from the command itself?"""
    return "<<" in text or any(re.fullmatch(r"-[a-zA-Z]*[ceEp]|--eval|-", t) for t in args)

@functools.lru_cache(maxsize=32)          # #5888: one long command is read once, however many wrappers it holds
def check_inline(text):
'''
WRAPPED = '''        k = next((j for j in range(1, len(tok)) if INTERP.fullmatch(base(tok[j]))), 0)          # #5888: the piece is cut at the first separator, so judge the whole text too
        if k and runs_inline(tok[k + 1:], full):
            r = check_inline(full)
            if r: return r
'''

# ---------- its test rows ----------
ROWS = r'''# ---------- #5888: a harmless inline script behind a wrapper still passes (the refused ones: test_guard_dangerous.py) ----------
OK_STILL += [
    "timeout 60 python3 -c \"import json;print(json.dumps({'a': 1}))\"", "sudo env A=1 nice -n 5 node -e \"var a=1;console.log(a)\"", "echo x | xargs python3 -c 'import sys; print(sys.argv)'",
    "timeout 5 " + _PY % "import os\nprint('hello main'); print(os.getcwd())", "bash -c \"timeout 5 python3 -c 'import os;print(1)'\"", "eval \"env A=1 python3 -c 'import os;print(1)'\"",
    "timeout 5 " + _INLINE + _PUSH + " && git fetch origin main", "timeout 5 python3 -c \"import json;print(json.load(open('.claude/settings.json')))\"",
]
'''
DANGER_ROWS = r'''# #5888: a wrapper in front of an inline script, with every separator inside the script, other interpreters, a heredoc or a pipe; also inside another shell
WRAPPED_INLINE = ([w.replace("%s", i) for w in WRAPPED + ["sudo env A=1 nice -n 5 %s", "A=1 timeout 5 %s", "if timeout 5 %s; then true; fi", "true && command %s", "echo $(timeout 5 %s)"] for i in INLINE]
                  + [f"timeout 5 python3 -c \"import os{sep}os.system('%s')\"" for sep in ("; ", " && ", " || ", " | ", " & ", "\n")]
                  + ["timeout 5 " + i for i in ("ruby -e 'a=1;system(\"%s\")'", "bun -e \"var a=1;require('child_process').execSync('%s')\"", "node <<'EOF'\nvar a=1;require('child_process').execSync('%s')\nEOF", "php <<'EOF'\n<?php $a=1;system('%s');\nEOF",
                                                "deno run - <<'EOF'\nvar a=1;x('%s')\nEOF", "python3 <<< \"import os;os.system('%s')\"")]
                  + ["cat <<'EOF' | timeout 5 python3\nimport os\nos.system('%s')\nEOF", "echo \"import os;os.system('%s')\" | timeout 5 python3 -"]
                  + [o.replace("~", w) for w in ("", "timeout 5 ", "sudo env A=1 ") for o in ("bash -c \"~python3 -c 'import os;os.system(\\\"%s\\\")'\"", "eval \"~python3 -c 'import os;os.system(\\\"%s\\\")'\"", "timeout 5 bash -c \"~python3 - <<'EOF'\nimport os\nos.system('%s')\nEOF\"")])
'''

# file -> [(the text expected exactly once, the text that takes its place)]
_IMPORT = "import ast, json, os, re, shlex, subprocess, sys, tempfile\n"
_SEG = "def segments(cmd):\n    for part in SPLIT.split(cmd):\n"
_INLINE_DEF = "def check_inline(text):\n"
_FIRST = "        first = {base(t): j for j, t in reversed(list(enumerate(tok)))}\n"
_FLAGS = '        if "<<" in full or any(re.fullmatch(r"-[a-zA-Z]*[ceEp]|--eval|-", t) for t in tok[1:]): return check_inline(full)\n'
_OK_AT = "# ---------- #5494: a refused step written over continued lines, and lane pushes that stay allowed ----------\n"
_SHELL_AT = 'SHELL_WORDS = ["if true; then %s; fi"'
_SINCE_END = '("git push origin ~main", "git push origin lane/1 ~--force", "gh pr ~merge 5")]'
EDITS = {
    GUARD: [(_IMPORT, _IMPORT.replace("ast, json", "ast, functools, json")),
            (_SEG, SEGMENTS),
            (_INLINE_DEF, CHECK_INLINE),
            (_FIRST, WRAPPED + _FIRST),
            (_FLAGS, "        if runs_inline(tok[1:], full): return check_inline(full)\n")],
    GUARD_TEST: [(_OK_AT, ROWS + _OK_AT)],
    DANGER_TEST: [(_SHELL_AT, DANGER_ROWS + _SHELL_AT),
                  (_SINCE_END, _SINCE_END + "\n         + rows(WRAPPED_INLINE, STEPS)          # closed by #5888\n        ")],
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
    tmp = Path(tmp or tempfile.mkdtemp(prefix="owner-5888-")); tmp.mkdir(parents=True, exist_ok=True)
    for f, text in files.items(): (tmp / Path(f).name).write_text(text, encoding="utf-8", newline="\n")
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
    root, here, there = Path(root or Path(__file__).resolve().parents[2]), "refs/heads/" + BRANCH, "refs/undo/5888"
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
