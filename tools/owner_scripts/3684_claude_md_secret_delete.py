#!/usr/bin/env python3
"""#3684 owner script (run by the owner, never by agents): adds the agent exception for the old-repo SECRET deletion to the 'Owner scripts' line of CLAUDE.md ON MAIN (owner decision 12 Dec 2026: agents may run it only after the automatic check that the new repos hold both secrets).
It never touches your working copy (mainsync stays clean): it takes CLAUDE.md from origin/main, changes the one line in a temporary git worktree
on the new branch owner/3684-claude-md, commits, pushes and opens the PR (tools/file.py pr). You then press Merge on that PR in GitHub.
Changes NOTHING when: main already has the rule or the expected line is not there exactly once. If the branch name is taken (an older try), it uses the next free name (-2, -3 ...); nothing is deleted.
Backup first: the current main CLAUDE.md is copied OUTSIDE the repo (your temp folder; the path is printed).
Undo: before the merge, close the PR (the script prints the exact branch delete command); after the merge, revert its commit.
Run from the repo root: python3 tools/owner_scripts/3684_claude_md_secret_delete.py   (add --check to only print what it would do; any other flag stops with exit 2)
Owner to-do item: claude-md-secret-delete-3684 (done when `#3684` is in CLAUDE.md on main)."""
import argparse, shutil, subprocess, sys, tempfile
from pathlib import Path

BASE = BRANCH = "owner/3684-claude-md"
OLD = "or touch money, privacy, deletes or force pushes are never auto-run;"
NEW = ("or touch money, privacy, deletes or force pushes are never auto-run (ONE owner exception, #3684: `tools/split/owner_delete_old_secrets.py`, the old repo's two deploy secrets only; "
       "it refuses unless an automatic check finds both secrets by name in every deploying repo; agents run it via `script_gate.py`; making the old repo private stays owner-only);")
TITLE = "CLAUDE.md: the old-repo secret deletion exception (#3684)"
BODY = ("Owner script `tools/owner_scripts/3684_claude_md_secret_delete.py`: adds the secret-deletion exception to the 'Owner scripts' line of CLAUDE.md for #3684 (owner decision 12 Dec 2026). "
        "Undo: close this PR, or revert it after the merge.")

def git(root, *a):
    p = subprocess.run(["git", *a], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")

def branch_name(root):
    """First free branch name (here and on GitHub): BASE, BASE-2, BASE-3 ..."""
    for i in range(1, 50):
        b = BASE if i == 1 else f"{BASE}-{i}"
        if git(root, "rev-parse", "--verify", "-q", "refs/heads/" + b)[0] != 0 and git(root, "ls-remote", "--exit-code", "--heads", "origin", b)[0] != 0: return b
    return BASE

def default_pr(root, branch=None):
    return subprocess.run([sys.executable, "tools/file.py", "pr", "--path", "CLAUDE.md", "--head", branch or BRANCH, "--title", TITLE, "--body", BODY], cwd=root).returncode

def main(root=None, open_pr=None, tmp=None, check=False):
    """check=True: change nothing (no fetch, no backup, no branch, no PR), print what would happen.
    -> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = Path(root or Path(__file__).resolve().parents[2])   # #4100: the repo root from this file, not the current folder
    if not (root / "CLAUDE.md").exists() or not (root / ".git").exists(): print("Run this from the repo root (CLAUDE.md not found). Nothing changed."); return 1
    if check: print("CHECK (dry run): nothing will be changed; reading the local copy of origin/main (no fetch).")
    rc, out = (0, "") if check else git(root, "fetch", "-q", "origin", "main")
    if rc: print(f"Cannot fetch main from GitHub: {out.strip()[:200]}. Nothing changed."); return 1
    rc, text = git(root, "show", "origin/main:CLAUDE.md")
    if rc: print("Cannot read CLAUDE.md on main. Nothing changed."); return 1
    if "#3684" in text: print("Already on main. Nothing changed."); return 0
    if text.count(OLD) != 1: print(f"The expected line is on main {text.count(OLD)} times (need exactly 1). Nothing changed."); return 1
    BRANCH = branch_name(root)
    if BRANCH != BASE: print(f"The branch {BASE} is taken (an older try); using {BRANCH}. Nothing is deleted. An older open PR with the old text is superseded: close it on GitHub if you like.")
    if check:
        print(f"CHECK: would back up main's CLAUDE.md outside the repo, make branch {BRANCH} in a temporary worktree, commit, push, open the PR. Nothing changed."); return 0
    tmp = Path(tmp or tempfile.mkdtemp(prefix="owner-3684-"))
    tmp.mkdir(parents=True, exist_ok=True)
    backup = tmp / "CLAUDE.md.bak-3684"
    backup.write_text(text, encoding="utf-8")
    print(f"Backup of main's CLAUDE.md: {backup}")
    wt = tmp / "wt"
    rc, out = git(root, "worktree", "add", "-q", "-b", BRANCH, str(wt), "origin/main")
    if rc: print(f"Cannot make the temporary worktree: {out.strip()[:200]}. Nothing changed."); return 1
    try:
        (wt / "CLAUDE.md").write_text(text.replace(OLD, NEW), encoding="utf-8")
        for step in (("commit", "-q", "-am", TITLE), ("push", "-q", "-u", "origin", BRANCH)):
            rc, out = git(wt, *step)
            if rc:
                print(f"git {step[0]} failed: {out.strip()[:200]}\nUndo: git branch -D {BRANCH}" + (f" and git push origin --delete {BRANCH}" if step[0] == "push" else "")); return 2
    finally:
        git(root, "worktree", "remove", "--force", str(wt))
    if (open_pr(root) if open_pr else default_pr(root, BRANCH)):
        print(f"The branch {BRANCH} is pushed, but opening the PR failed. Open it on GitHub, or undo: git push origin --delete {BRANCH}"); return 2
    print(f"Done: PR opened from {BRANCH}. Press Merge on it in GitHub. Undo: close the PR and run git push origin --delete {BRANCH} (after the merge: revert it).")
    return 0

def parse(argv):
    """Strict: any unknown flag or argument -> error, exit code 2 (argparse), before any change."""
    ap = argparse.ArgumentParser(description="#3684 owner script", allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
