#!/usr/bin/env python3
"""#1607 owner script (run by the owner, never by agents): puts the agent merge-approval rule into the 'Owner load' line of CLAUDE.md ON MAIN.
It never touches your working copy (mainsync stays clean): it takes CLAUDE.md from origin/main, changes the one line in a temporary git worktree
on the new branch owner/1607-claude-md, commits, pushes and opens the PR (tools/file.py pr). You then press Merge on that PR in GitHub.
Changes NOTHING when: main already has the rule, the expected line is not there exactly once, or the branch already exists (here or on GitHub).
Backup first: the current main CLAUDE.md is copied OUTSIDE the repo (your temp folder; the path is printed).
Undo: before the merge, close the PR and delete the branch (`git push origin --delete owner/1607-claude-md`); after the merge, revert its commit.
Run from the repo root: python3 tools/owner_scripts/1607_owner_load.py   (add --check to only print what it would do; any other flag stops with exit 2)
Owner to-do item: claude-md-approver-1607 (done when `approver.py` is in CLAUDE.md on main)."""
import argparse, shutil, subprocess, sys, tempfile
from pathlib import Path

BRANCH = "owner/1607-claude-md"
OLD = "and the merge OK of a Tier R / `owner-merge` PR after its Opus review."
NEW = ("and changes to the approval rules themselves (merge guard, approver, Tier R list, owner questions and answer recording). "
       "A Tier R / `owner-merge` PR with none of the KEEP items is approved by a separate Opus approver run bound to the exact head (#1607, `tools/runner/approver.py`); "
       "any new commit voids it, and each PR approved for him reaches him as one console notice (also in the Sunday round, where he can override it).")
TITLE = "CLAUDE.md: agent merge approval in the owner-load rule (#1607)"
BODY = ("Owner script `tools/owner_scripts/1607_owner_load.py`: updates the KEEP line of 'Owner load' in CLAUDE.md for the agent merge approval "
        "(#1607, `tools/runner/approver.py`). Part of #1607. Undo: close this PR, or revert it after the merge.")

def git(root, *a):
    p = subprocess.run(["git", *a], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")

def default_pr(root):
    return subprocess.run([sys.executable, "tools/file.py", "pr", "--path", "CLAUDE.md", "--head", BRANCH, "--title", TITLE, "--body", BODY], cwd=root).returncode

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
    if "approver.py" in text: print("Already on main. Nothing changed."); return 0
    if text.count(OLD) != 1: print(f"The expected line is on main {text.count(OLD)} times (need exactly 1). Nothing changed."); return 1
    if git(root, "rev-parse", "--verify", "-q", "refs/heads/" + BRANCH)[0] == 0 or git(root, "ls-remote", "--exit-code", "--heads", "origin", BRANCH)[0] == 0:
        print(f"Branch {BRANCH} already exists (a PR may be open already). Nothing changed."); return 1
    if check:
        print(f"CHECK: would back up main's CLAUDE.md outside the repo, make branch {BRANCH} in a temporary worktree, commit, push, open the PR. Nothing changed."); return 0
    tmp = Path(tmp or tempfile.mkdtemp(prefix="owner-1607-"))
    tmp.mkdir(parents=True, exist_ok=True)
    backup = tmp / "CLAUDE.md.bak-1607"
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
    if (open_pr or default_pr)(root):
        print(f"The branch {BRANCH} is pushed, but opening the PR failed. Open it on GitHub, or undo: git push origin --delete {BRANCH}"); return 2
    print(f"Done: PR opened from {BRANCH}. Press Merge on it in GitHub. Undo: close the PR and run git push origin --delete {BRANCH} (after the merge: revert it).")
    return 0

def parse(argv):
    """Strict: any unknown flag or argument -> error, exit code 2 (argparse), before any change."""
    ap = argparse.ArgumentParser(description="#1607 owner script", allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
