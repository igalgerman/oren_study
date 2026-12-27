#!/usr/bin/env python3
"""#5273 owner script (run by the owner, never by agents): the repo instructions say `Blocked by` is only for a real dependency.
Since #5268 the start rule keeps two runs on one file apart, but CLAUDE.md, the /bug, /idea and /task commands and the play-review skill still
say a shared screen or file gets `Blocked by`. One sentence changes in each of the five files; nothing else. The wording gate (#4112) refuses
this change (it adds a meaning word, and command files are not on its list), so it is his.
It never touches your working copy: it takes the files from origin/main, changes them in a temporary git worktree on branch owner/5273-blocked-by,
commits, pushes that branch and opens the PR (tools/file.py pr); you press Merge. Backup first: main's copies are saved OUTSIDE the repo (path printed).
Changes NOTHING when: main already has the new wording, or an expected sentence is not there exactly once.
Undo: before the merge close the PR and delete its branch; after the merge revert its commit.
  --check  = dry run: changes nothing, prints what it would do.   --diff = prints the exact change as a unified diff, changes nothing.
Run from any folder: python3 <repo>/tools/owner_scripts/5273_blocked_by_wording.py [--check|--diff]   (any other flag stops with exit 2)"""
import argparse, difflib, importlib.util, subprocess, sys, tempfile
from pathlib import Path

BASE = "owner/5273-blocked-by"
_CMD = ("Blocked by for overlaps).", "`Blocked by` only for a real dependency).")
EDITS = {   # file -> (old, new), the old text exactly once on main
    "CLAUDE.md": (
        "- Overlaps an open issue (same screen or same files)? Add `Blocked by: #n` so they run one after the other, never in parallel. "
        "`tools/file.py issue` does it automatically when the new issue names a file an open issue names (#2052).",
        "- `Blocked by: #n` is only for a real dependency, never for a shared screen or file (the start rule keeps two runs on one file apart, #5268); "
        "`tools/file.py issue` only notes the overlap."),
    ".claude/commands/bug.md": _CMD,
    ".claude/commands/idea.md": _CMD,
    ".claude/commands/task.md": _CMD,
    ".claude/skills/play-review/SKILL.md": (
        "Overlap with an open issue = `Blocked by: #n`.",
        "`Blocked by: #n` only for a real dependency, not a shared file (#5268)."),
}
TITLE = "Instructions: Blocked by is only for a real dependency (#5273)"
BODY = ("Owner script `tools/owner_scripts/5273_blocked_by_wording.py`: since #5268 the start rule keeps two runs on one file apart, so CLAUDE.md, "
        "the /bug, /idea, /task commands and the play-review skill now say `Blocked by` is only for a real dependency. Undo: close this PR, or revert it after the merge.")

def apply(texts):
    """texts = {file: text or None} -> ({file: new text} of the files still to change, error). Any unexpected file = an error and no change."""
    new = {}
    for f, (old, repl) in EDITS.items():
        t = texts.get(f)
        if t is None: return {}, f"{f} is not on main"
        if repl in t and old not in t: continue
        if t.count(old) != 1: return {}, f"the sentence expected in {f} is there {t.count(old)} times (need exactly 1)"
        new[f] = t.replace(old, repl)
    return new, ""

def unified(f, old, new): return "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), "a/" + f, "b/" + f, n=0))

def _helper():
    p = Path(__file__).resolve().parent / "3972_owner_scripts_rule.py"      # the same git helper as the other instruction-file scripts
    spec = importlib.util.spec_from_file_location("h3972", p); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

def _file_pr(root, branch):
    return subprocess.run([sys.executable, "tools/file.py", "pr", "--wait", "--path", "CLAUDE.md", "--head", branch, "--title", TITLE, "--body", BODY], cwd=root).returncode

def _free(H, root):
    for i in range(1, 50):
        b = BASE if i == 1 else f"{BASE}-{i}"
        if H.git(root, "rev-parse", "--verify", "-q", "refs/heads/" + b)[0] != 0 and H.git(root, "ls-remote", "--exit-code", "--heads", "origin", b)[0] != 0: return b
    return BASE

def main(root=None, check=False, diff=False, open_pr=_file_pr, tmp=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = Path(root or Path(__file__).resolve().parents[2]); H = _helper()   # #4100: the repo root from this file, not the current folder
    if not (root / ".git").exists(): print("Run this from the repo root (.git not found). Nothing changed."); return 1
    if not (check or diff):
        rc, out = H.git(root, "fetch", "-q", "origin", "main")
        if rc: print(f"Cannot fetch main from GitHub: {out.strip()[:200]}. Nothing changed."); return 1
    texts = {}
    for f in EDITS:
        rc, t = H.git(root, "show", "origin/main:" + f)
        texts[f] = None if rc else t
    new, err = apply(texts)
    if err: print(err + ". Nothing changed."); return 1
    if not new: print("Already done. Nothing changed."); return 0
    if diff: sys.stdout.write("".join(unified(f, texts[f], t) for f, t in new.items())); return 0
    if check: print(f"CHECK: would back up main's copies outside the repo, change one sentence in {', '.join(new)} on a new branch, commit, push it, open the PR. Nothing changed."); return 0
    branch = _free(H, root)
    tmp = Path(tmp or tempfile.mkdtemp(prefix="owner-5273-"))
    for f in new:
        b = tmp / "backup" / f; b.parent.mkdir(parents=True, exist_ok=True); b.write_bytes(texts[f].encode("utf-8"))
    print(f"Backup of main's copies: {tmp / 'backup'}")
    wt = tmp / "wt"; rc, out = H.git(root, "worktree", "add", "-q", "-b", branch, str(wt), "origin/main")
    if rc: print(f"Cannot make the temporary worktree: {out.strip()[:200]}. Nothing changed."); return 1
    try:
        for f, t in new.items(): (wt / f).write_bytes(t.encode("utf-8"))
        for step in (("commit", "-q", "-am", TITLE), ("push", "-q", "-u", "origin", branch)):
            rc, out = H.git(wt, *step)
            if rc:
                print(f"git {step[0]} failed: {out.strip()[:200]}\nUndo: git branch -D {branch}" + (f" and git push origin --delete {branch}" if step[0] == "push" else "")); return 2
    finally: H.git(root, "worktree", "remove", "--force", str(wt))
    if open_pr(root, branch):
        print(f"The branch {branch} is pushed, but opening the PR failed. Open it on GitHub. Undo: git push origin --delete {branch}"); return 2
    print(f"PR opened from {branch}. Press Merge on it in GitHub. Undo: close the PR and run git push origin --delete {branch} (after the merge: revert it). Done."); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description="#5273 owner script", allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--diff", action="store_true", help="print the exact change as a unified diff, change nothing")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, diff=a.diff))
