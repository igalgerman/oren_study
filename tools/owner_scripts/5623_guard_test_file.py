#!/usr/bin/env python3
"""#5623 owner script (agents never run it: it changes the command guard). Run 5449_guard_fixes.py and merge its PR FIRST: this one adds to those fixes.
What changes in .claude/hooks/guard.py (its test rows go into tools/runner/test_guard.py): `cat > tools/test_x.py <<'EOF'` (or `>>`, also tools/runner/test_*.py)
is read like the writing of a document: the quoted text is data, not commands. As for documents, only `git add/status` may follow it in the same command,
so a command that also runs the file, or sends to main, stays refused. A python step that edits a test file passes already with the #5449 fixes.
It never touches your working copy: it takes both files from origin/main and works in a temporary git worktree on the branch owner/5623-guard-test-file, commits, pushes and opens the PR.
The guard changes only when you merge that PR.
Backup first: both files as they are on main, OUTSIDE the repo (your temp folder; the path is printed).
Changes NOTHING when: main already has this, the #5449 fixes are not on main, a file is not as expected, or that branch already exists.
Undo: before the merge, close the PR (the branch delete command is printed); after the merge, revert its commit.
Run from any folder: python3 tools/owner_scripts/5623_guard_test_file.py   (--check only prints what it would do; any other flag stops with exit 2)"""
import argparse, subprocess, sys, tempfile
from pathlib import Path

GUARD, GUARD_TEST = ".claude/hooks/guard.py", "tools/runner/test_guard.py"
BRANCH = "owner/5623-guard-test-file"
TITLE = "Command guard: writing a test file by heredoc is not a push, by the owner's script (#5623)"
BODY = ("Opened by the owner's run of `tools/owner_scripts/5623_guard_test_file.py`. A quoted `cat` heredoc into a python test file is data, "
        "and only `git add/status` may follow it.\n\nTest: `tools/runner/test_guard.py` (CI). Undo: close this PR, or revert it after the merge.\n\nRefs #5623")

# a new line after the #5449 code, not a change inside it: the #5449 script still finds its own text on main
CODE = r'''# ---------- #5623: a python test file written by `cat` is data too: only `git add/status` may follow it, so nothing in the same command runs it ----------
TO_DOC = re.compile(TO_DOC.pattern + r"|[ \t]*>>?[ \t]*tools/(?:runner/)?test_\w+\.py[ \t]*")

'''
ROWS = r'''# ---------- #5623: a test file whose text sends to main of a throwaway repo ----------
_T = """def test_local_push(other):
    \"\"\"Shell equivalent for the temporary repository:
    git push origin main
    \"\"\"
    git(other, 'push', '-q', 'origin', 'HEAD:main')
EOF"""
OK_STILL += ["cat >> tools/test_x.py <<'EOF'\n" + _T, "cat > tools/runner/test_x.py <<'EOF'\n" + _T + "\ngit add tools/runner/test_x.py"]
BYPASS += [f"cat > {p} <<'EOF'\n{_T}" for p in ("tools/x.py", "tools/../test_x.py", ".claude/hooks/test_x.py")] + [
    "cat > tools/test_x.py <<'EOF'\n" + _T + "\n" + x for x in ("git push origin main", "python3 tools/test_x.py")]

'''
# file -> (the line that must be there exactly once, the text put in front of it)
EDITS = {
    GUARD: ("# ---------- #1860 lane A ----------\n", CODE),
    GUARD_TEST: ("# ---------- #5449: false stops that pass now", ROWS),
}

def plan(files):
    """files: {path: text or None} -> ('done', None), ('change', {path: new text}) or (why it is not as expected, None)."""
    if all(new + old in (files.get(f) or "") for f, (old, new) in EDITS.items()): return "done", None
    if "\nTO_DOC = re.compile(" not in (files.get(GUARD) or ""): return "the #5449 fixes are not there (run 5449_guard_fixes.py and merge its PR first)", None
    out = {}
    for f, (old, new) in EDITS.items():
        text = files.get(f) or ""
        if new in text or text.count(old) != 1: return f"{f} is not as expected near: {old.strip()} (are the #5449 fixes complete?)", None
        out[f] = text.replace(old, new + old)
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
    if status == "done": print("This guard fix is already on main. Nothing changed."); return 0
    if status != "change": print(f"Not as expected on main: {status}. Nothing changed."); return 1
    if git(root, "rev-parse", "--verify", "-q", "refs/heads/" + BRANCH)[0] == 0 or git(root, "ls-remote", "--exit-code", "--heads", "origin", BRANCH)[0] != 2:
        print(f"The branch {BRANCH} already exists (an earlier run?), or GitHub did not answer: look for its PR. Nothing changed."); return 1
    if check:
        print(f"CHECK: would back up {' and '.join(EDITS)} outside the repo, change them on the new branch {BRANCH} in a temporary worktree, commit, push and open one PR. Nothing changed."); return 0
    tmp = Path(tmp or tempfile.mkdtemp(prefix="owner-5623-")); tmp.mkdir(parents=True, exist_ok=True)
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
