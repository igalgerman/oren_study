#!/usr/bin/env python3
"""#4112 owner script (run by the owner, never by agents): puts the wording-only rule into the 'Owner scripts' line of CLAUDE.md ON MAIN:
instruction-file edits that only change wording may be run by agents after a reviewer approves the exact diff AND the owner says yes in chat
(tools/runner/wording_gate.py). Permissions, settings, keys, money, privacy, deletes, force pushes, approvals stay owner-only (the hard-stop line keeps them).
It replaces words in four sentences of that line (CLAUDE.md is near its size cap: the result must be at most 10500 characters, else Nothing changed).
It never touches your working copy: it takes CLAUDE.md from origin/main, changes it in a temporary git worktree on branch owner/4112-claude-md,
commits, pushes and opens the PR (tools/file.py pr); you press Merge. Backup first: main's CLAUDE.md is copied OUTSIDE the repo (path printed).
Changes NOTHING when: main already has the rule, or an expected sentence is not there exactly once.
Undo: before the merge close the PR and delete its branch; after the merge revert its commit.
  --check  = dry run: changes nothing, prints what it would do.   --diff = prints the exact change as a unified diff, changes nothing.
Run from the repo root: python3 tools/owner_scripts/4112_wording_gate_rule.py [--check|--diff]   (any other flag stops with exit 2)"""
import argparse, difflib, importlib.util, shutil, subprocess, sys, tempfile
from pathlib import Path

BASE = "owner/4112-claude-md"
MARK = "#4112"
CAP = 10500
REPO = (   # (old, new), each exactly once on main
    ("Scripts that edit CLAUDE.md or settings, show a secret, or touch money, privacy, irreversible deletes or force pushes are never auto-run.",
     "Scripts that change settings, secrets, money, privacy, deletes, force pushes or a rule's meaning are never auto-run; wording-only instruction edits run via `wording_gate.py` (reviewer approves the diff + owner's chat yes, #4112)."),
    ("Every script has `--check` (dry run, changes nothing) and refuses any unknown flag with exit 2;", "Every script has `--check` (dry run) and refuses unknown flags (exit 2);"),
    ("the script backs up first, changes nothing if something is unexpected, and says how to undo.", "the script backs up first, changes nothing if unexpected, says how to undo."),
    (" (an Acceptance line; `tools/owner_run.py` runs them; CI checks, #2547)", " (Acceptance line; `tools/owner_run.py` runs them; CI checks, #2547)"),
    ("Agents run it only through `tools/runner/script_gate.py` after an independent Opus approver approves it (#2422); no approval = it stays an owner to-do card.",
     "Agents run it only via `tools/runner/script_gate.py` after an independent Opus approver approves (#2422); else it stays an owner to-do card."),
)
TITLE = "CLAUDE.md: agents may run wording-only instruction edits after review + owner chat yes (#4112)"
BODY = ("Owner script `tools/owner_scripts/4112_wording_gate_rule.py`: the 'Owner scripts' line of CLAUDE.md names the wording-only class "
        "(tools/runner/wording_gate.py). Hard stops unchanged. Undo: close this PR, or revert it after the merge.")

def apply(text):
    """-> (new text, error). Error = '' when every old sentence is there exactly once and the result fits the cap."""
    for old, _ in REPO:
        if text.count(old) != 1: return text, f"a sentence expected in CLAUDE.md is there {text.count(old)} times (need exactly 1): '{old[:60]}...'"
    new = text
    for old, repl in REPO: new = new.replace(old, repl)
    return (new, "") if len(new) <= CAP else (text, f"CLAUDE.md would be {len(new)} characters (cap {CAP})")

def unified(old, new): return "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), "a/CLAUDE.md", "b/CLAUDE.md", n=0))

def _helper():
    p = Path(__file__).resolve().parent / "3972_owner_scripts_rule.py"      # the same git / PR helpers as the other CLAUDE.md scripts
    spec = importlib.util.spec_from_file_location("h3972", p); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

def main(root=None, check=False, diff=False, open_pr=None, tmp=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = Path(root or Path(__file__).resolve().parents[2]); H = _helper()   # #4100: the repo root from this file, not the current folder
    if not (root / "CLAUDE.md").exists() or not (root / ".git").exists(): print("Run this from the repo root (CLAUDE.md not found). Nothing changed."); return 1
    rc, out = (0, "") if (check or diff) else H.git(root, "fetch", "-q", "origin", "main")
    if rc: print(f"Cannot fetch main from GitHub: {out.strip()[:200]}. Nothing changed."); return 1
    rc, text = H.git(root, "show", "origin/main:CLAUDE.md")
    if rc: print("Cannot read CLAUDE.md on main. Nothing changed."); return 1
    if MARK in text: print("Already done. Nothing changed."); return 0
    new, err = apply(text)
    if err: print(err + ". Nothing changed."); return 1
    if diff: sys.stdout.write(unified(text, new)); return 0
    if check: print(f"CHECK: would back up main's CLAUDE.md outside the repo, replace words in {len(REPO)} sentences ({len(text)} -> {len(new)} characters) on a new branch, commit, push, open the PR. Nothing changed."); return 0
    branch = _free(H, root)
    tmp = Path(tmp or tempfile.mkdtemp(prefix="owner-4112-")); tmp.mkdir(parents=True, exist_ok=True)
    backup = tmp / "CLAUDE.md.bak-4112"; backup.write_text(text, encoding="utf-8", newline="\n"); print(f"Backup of main's CLAUDE.md: {backup}")
    wt = tmp / "wt"; rc, out = H.git(root, "worktree", "add", "-q", "-b", branch, str(wt), "origin/main")
    if rc: print(f"Cannot make the temporary worktree: {out.strip()[:200]}. Nothing changed."); return 1
    try:
        (wt / "CLAUDE.md").write_text(new, encoding="utf-8", newline="\n")
        for step in (("commit", "-q", "-am", TITLE), ("push", "-q", "-u", "origin", branch)):
            rc, out = H.git(wt, *step)
            if rc:
                print(f"git {step[0]} failed: {out.strip()[:200]}\nUndo: git branch -D {branch}" + (f" and git push origin --delete {branch}" if step[0] == "push" else "")); return 2
    finally: H.git(root, "worktree", "remove", "--force", str(wt))
    if (open_pr(root, branch) if open_pr else subprocess.run([sys.executable, "tools/file.py", "pr", "--wait", "--path", "CLAUDE.md", "--head", branch, "--title", TITLE, "--body", BODY], cwd=root).returncode):
        print(f"The branch {branch} is pushed, but opening the PR failed. Open it on GitHub, or undo: git push origin --delete {branch}"); return 2
    print(f"PR opened from {branch}. Press Merge on it in GitHub. Undo: close the PR and run git push origin --delete {branch} (after the merge: revert it). Done."); return 0

def _free(H, root):
    for i in range(1, 50):
        b = BASE if i == 1 else f"{BASE}-{i}"
        if H.git(root, "rev-parse", "--verify", "-q", "refs/heads/" + b)[0] != 0 and H.git(root, "ls-remote", "--exit-code", "--heads", "origin", b)[0] != 0: return b
    return BASE

def parse(argv):
    ap = argparse.ArgumentParser(description="#4112 owner script", allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--diff", action="store_true", help="print the exact change as a unified diff, change nothing")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, diff=a.diff))
