#!/usr/bin/env python3
"""#3972 owner script (run by the owner, never by agents): writes the rule "agents run owner scripts themselves wherever the hard stops allow;
what stays his is ONE ready command" into the CLAUDE.md files.
Repo CLAUDE.md: it never touches your working copy (mainsync stays clean): it takes CLAUDE.md from origin/main, changes two sentences in a
temporary git worktree on the new branch owner/3972-claude-md, commits, pushes and opens the PR (tools/file.py pr). You then press Merge on it.
Your own ~/.claude/CLAUDE.md (if it exists): one sentence changes, after a copy to CLAUDE.md.bak-3972 next to it.
Changes NOTHING when: both already have the rule, or an expected sentence is not there exactly once. A taken branch name gets -2, -3 ...
Backup first: main's CLAUDE.md is copied OUTSIDE the repo (your temp folder; the path is printed).
Undo: before the merge, close the PR and delete its branch; after the merge, revert its commit; user file: copy CLAUDE.md.bak-3972 back.
Run from the repo root: python3 tools/owner_scripts/3972_owner_scripts_rule.py   (add --check to only print what it would do; any other flag stops with exit 2)
Owner to-do item: claude-md-owner-scripts-3972 (done when `#3972` is in CLAUDE.md on main)."""
import argparse, shutil, subprocess, sys, tempfile
from pathlib import Path

BASE = "owner/3972-claude-md"
MARK = "#3972"
REPO = (   # (old sentence, new sentence), each exactly once on main
    ("A change the owner applies himself is delivered as a ready script he runs (#1486, owner 30 Nov 2026), not as manual steps:",
     "Owner scripts (#3972): agents run them where hard stops allow; his is ONE ready command (`owner_run.py --cmd <id>`), not steps (#1486):"),
    ("The owner to-do item for it has the script as its step and a done check.",
     "Only his get a to-do item: that command and a done check."),
)
USER_OLD = "Agents write the script; only the owner runs it."
USER_NEW = ("Agents write the script and run it themselves only as the 'Owner scripts (#2422)' rule below allows; what stays the owner's is ONE ready "
            "command, copied to the clipboard when possible, never manual steps (#3972).")
TITLE = "CLAUDE.md: agents run owner scripts; the owner gets one ready command (#3972)"
BODY = ("Owner script `tools/owner_scripts/3972_owner_scripts_rule.py`: changes the owner-script sentences of 'Owner load' in CLAUDE.md "
        "(owner decision 13 Dec 2026). Hard stops unchanged. Undo: close this PR, or revert it after the merge.")

def git(root, *a):
    p = subprocess.run(["git", *a], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + ((p.stderr or "") if p.returncode else "")   # (#5260) a warning is not file text

def branch_name(root):
    """First free branch name (here and on GitHub): BASE, BASE-2, BASE-3 ..."""
    for i in range(1, 50):
        b = BASE if i == 1 else f"{BASE}-{i}"
        if git(root, "rev-parse", "--verify", "-q", "refs/heads/" + b)[0] != 0 and git(root, "ls-remote", "--exit-code", "--heads", "origin", b)[0] != 0: return b
    return BASE

def default_pr(root, branch):
    return subprocess.run([sys.executable, "tools/file.py", "pr", "--wait", "--path", "CLAUDE.md", "--head", branch, "--title", TITLE, "--body", BODY], cwd=root).returncode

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
    uf = Path(home or Path.home()) / ".claude" / "CLAUDE.md"
    ub = uf.read_bytes() if uf.exists() else None
    do_main, do_user = MARK not in text, ub is not None and MARK.encode() not in ub
    if not do_main and not do_user: print("Already done. Nothing changed."); return 0
    if do_main:
        for old, _ in REPO:
            if text.count(old) != 1: print(f"A sentence expected in CLAUDE.md on main is there {text.count(old)} times (need exactly 1): '{old[:60]}...'. Nothing changed."); return 1
    if do_user and ub.count(USER_OLD.encode()) != 1:
        print(f"The sentence '{USER_OLD}' is in {uf} {ub.count(USER_OLD.encode())} times (need exactly 1). Nothing changed."); return 1
    if check:
        if do_main: print("CHECK: would back up main's CLAUDE.md outside the repo, change two sentences on a new branch, commit, push, open the PR.")
        if do_user: print(f"CHECK: would copy {uf} to {uf.name}.bak-3972 and change one sentence in it.")
        print("Nothing changed."); return 0
    if do_main:
        branch = branch_name(root)
        tmp = Path(tmp or tempfile.mkdtemp(prefix="owner-3972-")); tmp.mkdir(parents=True, exist_ok=True)
        backup = tmp / "CLAUDE.md.bak-3972"; backup.write_text(text, encoding="utf-8", newline="\n"); print(f"Backup of main's CLAUDE.md: {backup}")
        wt = tmp / "wt"
        rc, out = git(root, "worktree", "add", "-q", "-b", branch, str(wt), "origin/main")
        if rc: print(f"Cannot make the temporary worktree: {out.strip()[:200]}. Nothing changed."); return 1
        new = text
        for old, repl in REPO: new = new.replace(old, repl)
        try:
            (wt / "CLAUDE.md").write_text(new, encoding="utf-8", newline="\n")
            for step in (("commit", "-q", "-am", TITLE), ("push", "-q", "-u", "origin", branch)):
                rc, out = git(wt, *step)
                if rc:
                    print(f"git {step[0]} failed: {out.strip()[:200]}\nUndo: git branch -D {branch}" + (f" and git push origin --delete {branch}" if step[0] == "push" else "")); return 2
        finally:
            git(root, "worktree", "remove", "--force", str(wt))
        if (open_pr(root) if open_pr else default_pr(root, branch)):
            print(f"The branch {branch} is pushed, but opening the PR failed. Open it on GitHub, or undo: git push origin --delete {branch}"); return 2
        print(f"PR opened from {branch}. Press Merge on it in GitHub. Undo: close the PR and run git push origin --delete {branch} (after the merge: revert it).")
    if do_user:
        bak = uf.with_name(uf.name + ".bak-3972"); shutil.copy2(uf, bak); print(f"Backup of your user CLAUDE.md: {bak}")
        uf.write_bytes(ub.replace(USER_OLD.encode(), USER_NEW.encode()))
        print(f"Your user CLAUDE.md is updated. Undo: copy {bak} back.")
    print("Done."); return 0

def parse(argv):
    """Strict: any unknown flag or argument -> error, exit code 2 (argparse), before any change."""
    ap = argparse.ArgumentParser(description="#3972 owner script", allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
