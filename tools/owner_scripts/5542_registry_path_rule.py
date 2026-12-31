#!/usr/bin/env python3
"""#5542 owner script (run by the owner, never by agents): CLAUDE.md names the owner script registry as it is now, one file per script.
The line "register it in `tools/owner_scripts/registry.json`" becomes "... `tools/owner_scripts/registry/<id>.json`" (#5281). Nothing else changes.
The wording gate (#4112) refuses that line, so it is his. It never touches your working copy: it takes CLAUDE.md from origin/main, changes it in a
temporary git worktree on branch owner/5542-registry-path, commits, pushes that branch and opens one PR; CLAUDE.md changes when that PR is merged.
Backup first: main's CLAUDE.md is saved OUTSIDE the repo (your temp folder; the path is printed).
Changes NOTHING when: main already has the new text, the old text is not there exactly once, or the branch already exists.
  --check  = dry run: changes nothing, prints what it would do.
  --undo   = before the merge: deletes the branch (that closes the PR); after the merge: opens a PR that puts the old text back.
Run from any folder: python3 <repo>/tools/owner_scripts/5542_registry_path_rule.py [--check] [--undo]   (any other flag stops with exit 2)"""
import argparse, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print

FILE = "CLAUDE.md"
OLD, NEW = "tools/owner_scripts/registry.json", "tools/owner_scripts/registry/<id>.json"
SHORT = "register it in its `registry.json`"   # the line as an earlier 4119 script left it, if that PR was merged first
BRANCH = "owner/5542-registry-path"
TITLE = "Instructions: the owner script registry is one file per script (#5542)"
BODY = (f"Opened by the owner's run of `tools/owner_scripts/5542_registry_path_rule.py`: CLAUDE.md now names `{NEW}` instead of `{OLD}` (#5281).\n\n"
        "Undo: close this PR, or run the script with --undo after the merge.\n\nFixes #5542")
UNDO_TITLE = "Instructions: put the old owner script registry name back (#5542 undo)"
UNDO_BODY = "Opened by `tools/owner_scripts/5542_registry_path_rule.py --undo`: puts the old registry file name back in CLAUDE.md (#5542)."

def plan(text, undo=False):
    """-> ('done', None), ('change', new text) or (why it is not as expected, None)."""
    old, new = (NEW, OLD) if undo else (OLD, NEW)
    if text is None: return f"{FILE} is not on main", None
    if text.count(old) == 0 and text.count(new) == 1: return "done", None   # also when 4119 (which writes the new name) was merged first
    if not undo and text.count(SHORT) == 1 and OLD not in text and NEW not in text: return "change", text.replace(SHORT, f"register it in `{NEW}`")
    if text.count(old) != 1 or text.count(new) != 0: return f"expected the text '{old}' exactly once and '{new}' not at all (found {text.count(old)} and {text.count(new)})", None
    return "change", text.replace(old, new)

def git(root, *a):
    p = subprocess.run(["git", *a], cwd=root, capture_output=True)
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace").strip()[:300]

def file_pr(root, branch, title, body):
    return subprocess.run([sys.executable, "tools/file.py", "pr", "--wait", "--path", FILE, "--head", branch, "--title", title, "--body", body], cwd=root).returncode

def on_origin(root, branch):
    """-> True / False, or None when GitHub did not answer."""
    return {0: True, 2: False}.get(git(root, "ls-remote", "--exit-code", "--heads", "origin", branch)[0])

def main(check=False, undo=False, root=None, tmp=None, open_pr=file_pr):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = Path(root or Path(__file__).resolve().parents[2])   # #4100: the repo root from this file, not the current folder
    if check: print("CHECK (dry run): reads the local copy of origin/main (no fetch).")
    else:
        rc, _, err = git(root, "fetch", "-q", "origin", "main")
        if rc: print(f"Cannot fetch main from GitHub: {err}. Nothing changed."); return 1
    rc, text, _ = git(root, "show", "origin/main:" + FILE)
    text = None if rc else text
    status, new = plan(text, undo)
    branch = BRANCH
    if undo:
        if text is not None and NEW not in text:          # not merged: drop the branch, which closes the PR
            there = on_origin(root, BRANCH)
            if there is None: print("GitHub did not answer. Nothing changed."); return 1
            local = git(root, "rev-parse", "--verify", "-q", "refs/heads/" + BRANCH)[0] == 0
            if not (there or local): print("Nothing to undo: main has no change and there is no branch. Nothing changed."); return 0
            if check: print(f"CHECK: would delete the branch {BRANCH} (that closes its PR). Nothing changed."); return 0
            if there:
                rc, _, err = git(root, "push", "-q", "origin", "--delete", BRANCH)
                if rc: print(f"Cannot delete the branch on GitHub: {err}. Nothing changed."); return 1
            if local: git(root, "branch", "-q", "-D", BRANCH)
            print(f"Done: the branch {BRANCH} is deleted, its PR is closed. CLAUDE.md on main never changed."); return 0
        branch = BRANCH + "-undo"
    if status == "done": print("Already done. Nothing changed."); return 0
    if status != "change": print(f"Not as expected on main: {status}. Nothing changed."); return 1
    if git(root, "rev-parse", "--verify", "-q", "refs/heads/" + branch)[0] == 0 or on_origin(root, branch) is not False:
        print(f"The branch {branch} already exists (an earlier run?), or GitHub did not answer: look for its PR. Nothing changed."); return 1
    if check:
        print(f"CHECK: would back up main's {FILE} outside the repo, change one file name in it on the new branch {branch}, commit, push and open one PR. Nothing changed."); return 0
    tmp = Path(tmp or tempfile.mkdtemp(prefix="owner-5542-")); (tmp / "backup").mkdir(parents=True, exist_ok=True)
    (tmp / "backup" / FILE).write_bytes(text.encode("utf-8"))
    print(f"Backup of main's {FILE}: {tmp / 'backup' / FILE}")
    title, body = (UNDO_TITLE, UNDO_BODY) if undo else (TITLE, BODY)
    wt, drop = tmp / "wt", f"git branch -D {branch}"
    rc, _, err = git(root, "worktree", "add", "-q", "--no-track", "-b", branch, str(wt), "origin/main")
    if rc: print(f"Cannot make the temporary worktree: {err}. Undo: {drop} (if it was made)."); return 2
    try:
        (wt / FILE).write_bytes(new.encode("utf-8"))
        for step in (("commit", "-q", "-m", title, "--", FILE), ("push", "-q", "-u", "origin", branch)):
            rc, _, err = git(wt, *step)
            if rc: print(f"git {step[0]} failed: {err}\nUndo: {drop}"); return 2
    finally: git(root, "worktree", "remove", "--force", str(wt))
    if open_pr(root, branch, title, body):
        print(f"The branch {branch} is pushed, but the PR did not open. Open it on GitHub. Undo: git push origin --delete {branch}"); return 2
    print(f"Done: one PR is open from {branch}. Merge it on GitHub; CLAUDE.md changes only then."
          + ("" if undo else "\nUndo: " + _py.cmd("tools/owner_scripts/5542_registry_path_rule.py --undo")))
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description="#5542 owner script", allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--undo", action="store_true", help="delete the branch, or after the merge open a PR that puts the old text back")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file; #4113: a held script refuses
    except ModuleNotFoundError: pass
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, undo=a.undo))
