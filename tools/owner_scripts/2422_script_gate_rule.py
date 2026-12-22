#!/usr/bin/env python3
"""#2422 owner script (run by the owner, never by agents): changes the CLAUDE.md rule "The agents never run it" (owner scripts) ON MAIN to: an agent runs an owner script
only through tools/runner/script_gate.py after an independent Opus approver approves; no approval = an owner card.
It never touches your working copy (mainsync stays clean): it takes CLAUDE.md from origin/main, changes the one sentence in a temporary git worktree on the new branch
owner/2422-claude-md, commits, pushes and opens the PR (tools/file.py pr). You then press Merge on that PR in GitHub.
It also adds a short block to your own ~/.claude/CLAUDE.md (if that file exists), after copying it to ~/.claude/CLAUDE.md.bak-2422.
Changes NOTHING when: main already has the rule, the expected sentence is not there exactly once, or the branch already exists (here or on GitHub).
Backup first: main's CLAUDE.md is copied OUTSIDE the repo (your temp folder; the path is printed).
Undo: before the merge, close the PR and `git push origin --delete owner/2422-claude-md`; after the merge, revert its commit; user file: copy ~/.claude/CLAUDE.md.bak-2422 back.
Run from the repo root: python3 tools/owner_scripts/2422_script_gate_rule.py   (add --check to only print what it would do; any other flag stops with exit 2)
Owner to-do item: done when `script_gate.py` is in CLAUDE.md on main (check main-has:CLAUDE.md=script_gate.py)."""
import argparse, shutil, subprocess, sys, tempfile
from pathlib import Path

BRANCH = "owner/2422-claude-md"
OLD = "The agents never run it."
NEW = ("Agents run it only through `tools/runner/script_gate.py` after an independent Opus approver approves it (#2422); no approval = it stays an owner to-do card. "
       "Scripts that edit CLAUDE.md or settings, show a secret, or touch money, privacy, irreversible deletes or force pushes are never auto-run.")
MARK = "script_gate.py"
USER_BLOCK = "\n## Owner scripts (#2422)\n- " + NEW + "\n"
TITLE = "CLAUDE.md: agents may run an owner script after an Opus approver approves it (#2422)"
BODY = ("Owner script `tools/owner_scripts/2422_script_gate_rule.py`: changes the owner-script sentence of 'Owner load' in CLAUDE.md for the script gate "
        "(#2422, `tools/runner/script_gate.py`). Undo: close this PR, or revert it after the merge.")

def git(root, *a):
    p = subprocess.run(["git", *a], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")

def default_pr(root):
    return subprocess.run([sys.executable, "tools/file.py", "pr", "--wait", "--path", "CLAUDE.md", "--head", BRANCH, "--title", TITLE, "--body", BODY], cwd=root).returncode

def user_file(home=None): return Path(home or Path.home()) / ".claude" / "CLAUDE.md"

def main(root=None, open_pr=None, tmp=None, check=False, home=None):
    """check=True: change nothing (no fetch, no backup, no branch, no PR, no user file), print what would happen.
    -> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = Path(root or Path(__file__).resolve().parents[2])   # #4100: the repo root from this file, not the current folder
    if not (root / "CLAUDE.md").exists() or not (root / ".git").exists(): print("Run this from the repo root (CLAUDE.md not found). Nothing changed."); return 1
    if check: print("CHECK (dry run): nothing will be changed; reading the local copy of origin/main (no fetch).")
    rc, out = (0, "") if check else git(root, "fetch", "-q", "origin", "main")
    if rc: print(f"Cannot fetch main from GitHub: {out.strip()[:200]}. Nothing changed."); return 1
    rc, text = git(root, "show", "origin/main:CLAUDE.md")
    if rc: print("Cannot read CLAUDE.md on main. Nothing changed."); return 1
    uf = user_file(home); ut = uf.read_text(encoding="utf-8") if uf.exists() else None
    do_main, do_user = MARK not in text, ut is not None and MARK not in ut
    if not do_main and not do_user: print("Already done. Nothing changed."); return 0
    if do_main:
        if text.count(OLD) != 1: print(f"The expected sentence is on main {text.count(OLD)} times (need exactly 1). Nothing changed."); return 1
        if git(root, "rev-parse", "--verify", "-q", "refs/heads/" + BRANCH)[0] == 0 or git(root, "ls-remote", "--exit-code", "--heads", "origin", BRANCH)[0] == 0:
            print(f"Branch {BRANCH} already exists (a PR may be open already). Nothing changed."); return 1
    if check:
        if do_main: print(f"CHECK: would back up main's CLAUDE.md outside the repo, make branch {BRANCH} in a temporary worktree, commit, push, open the PR.")
        if do_user: print(f"CHECK: would copy {uf} to {uf.name}.bak-2422 and add a short block to it.")
        print("Nothing changed."); return 0
    if do_user:
        shutil.copy2(uf, uf.with_name(uf.name + ".bak-2422")); print(f"Backup of your user CLAUDE.md: {uf}.bak-2422")
        uf.write_text(ut.rstrip("\n") + "\n" + USER_BLOCK, encoding="utf-8")
    if not do_main: print(f"Done (user file only). Undo: copy {uf}.bak-2422 back."); return 0
    tmp = Path(tmp or tempfile.mkdtemp(prefix="owner-2422-")); tmp.mkdir(parents=True, exist_ok=True)
    backup = tmp / "CLAUDE.md.bak-2422"; backup.write_text(text, encoding="utf-8"); print(f"Backup of main's CLAUDE.md: {backup}")
    wt = tmp / "wt"
    rc, out = git(root, "worktree", "add", "-q", "-b", BRANCH, str(wt), "origin/main")
    if rc: print(f"Cannot make the temporary worktree: {out.strip()[:200]}. Repo unchanged." + (f" Undo the user file: copy {uf}.bak-2422 back." if do_user else "")); return 2 if do_user else 1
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
    ap = argparse.ArgumentParser(description="#2422 owner script", allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
