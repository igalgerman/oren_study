#!/usr/bin/env python3
"""#4483 owner script (run by the owner, never by agents): writes the groomer rule of 15/16 Dec 2026 (epic #4342) into CLAUDE.md ON MAIN.
To stay under the CLAUDE.md size cap (tools/runner/startup.py, 10500) a few side notes are dropped; no other rule changes. --diff shows every word.
One run does everything: it never touches your working copy; it takes CLAUDE.md from origin/main, changes it in a temporary git worktree on branch
owner/4483-claude-md, commits, pushes and opens the PR (tools/file.py pr). Merging is your own press: auto-merge does not stay on for instruction-file changes.
Backup first: main's CLAUDE.md is copied OUTSIDE the repo (your temp folder; the path is printed).
Changes NOTHING when: main already has the rule, an expected sentence is not there exactly once, or the result would be over the cap.
Undo: run it again with --undo (same kind of PR, takes the rule out and puts the side notes back).
  --check = dry run: changes nothing, prints what it would do.   --diff = prints the exact change, changes nothing.
Run: python3 tools/owner_scripts/4483_groomer_rule.py [--check|--diff|--undo]   (any other flag stops with exit 2)"""
import argparse, difflib, subprocess, sys, tempfile
from pathlib import Path

BASE = "owner/4483-claude-md"
CAP = 10500
ANCHOR = "- A worker does only its own issue. Something else found? Open a new issue (after the check above), don't fix it on the side."
RULE = ("- Groomer (inbox, #4342; each part only once built and on): closes, merges, edits, re-prioritises tasks when a second Opus check agrees, with undo. "
        "Owner and game tasks: ask him before closing (one question a day at most; no answer = keep); keep his words. "
        "Money, privacy, secrets, kid safety: never auto-closed. Running tasks: untouched. One owner summary a day.")
ADDING = "\n- Adding a project = one `[project.<name>]` block in `projects.toml`; the dashboard lists it with no code change."
def trims():
    """(old, new): side notes only; each old exactly once on main, each new exactly once after (so --undo can find it). The repo name comes from
    projects.toml, imported here and not at the top: the flag check must also work on a lone copy of this file."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1])); import projects
    repo = projects.repo_for("infra")
    return (
        ("; the nightly report has a `CONFLICTS:` line with the top causes of conflict-resolve runs.", "."),
        (ADDING, ""),
        ("Use the helper `oren2/tests/walk.js` (example: `tests/walk.test.js`). Not just the screens you looked at.", "Use the helper `oren2/tests/walk.js`."),   # game-tree-ok: quoted CLAUDE.md wording, no path is read
        ("at the repo root (created lazily).", "at the repo root."),
        ("`oren2/tests/run.sh` (all suites, in parallel) runs", "`oren2/tests/run.sh` runs"),   # game-tree-ok: quoted CLAUDE.md wording, no path is read
        (f"currently {repo} (the old repo {repo.split('/')[0]}/a is history only).", f"currently {repo}."),
    )
# where an empty "new" leaves nothing to find, --undo puts the text back after this line
AFTER = {ADDING: "- File every issue, PR and owner question through"}
TITLE = "CLAUDE.md: the groomer rule of the task-hygiene plan (#4483)"
BODY = ("Owner script `tools/owner_scripts/4483_groomer_rule.py` (epic #4342, owner decisions of 15 and 16 Dec): adds the groomer rule to 'One backlog'; "
        "drops a few side notes to stay under the size cap. Undo: run the script with --undo.")

def apply(text):
    """-> (new text, error). Every trimmed sentence and the anchor exactly once; the result under the cap."""
    pairs = trims()
    for old in [o for o, _ in pairs] + [ANCHOR]:
        if text.count(old) != 1: return text, f"a sentence expected in CLAUDE.md is there {text.count(old)} times (need exactly 1): '{old.strip()[:60]}...'"
    new = text
    for old, repl in pairs: new = new.replace(old, repl)
    new = new.replace(ANCHOR, ANCHOR + "\n" + RULE)
    return (new, "") if len(new) <= CAP else (text, f"CLAUDE.md would be {len(new)} characters (cap {CAP})")

def revert(text):
    """-> (text without the rule and with the side notes back, error)."""
    if text.count("\n" + RULE) != 1: return text, "the rule line is not in CLAUDE.md as this script wrote it: take it out by a normal PR"
    new = text.replace("\n" + RULE, "")
    for old, repl in trims():
        if old in new: continue
        if repl:
            if new.count(repl) != 1 and repl != ".": return text, f"cannot find where to put back '{old.strip()[:50]}...'"
            if repl == ".":   # the CONFLICTS note: back at the end of the bullet that names #2052
                if new.count("(#2052).") != 1: return text, "cannot find where to put back the CONFLICTS note"
                new = new.replace("(#2052).", "(#2052)" + old)
            else: new = new.replace(repl, old)
        else:
            lines = new.split("\n"); at = [i for i, l in enumerate(lines) if l.startswith(AFTER[old])]
            if len(at) != 1: return text, f"cannot find where to put back '{old.strip()[:50]}...'"
            end = at[0] + 1; lines[end:end] = old.lstrip("\n").split("\n"); new = "\n".join(lines)
    return new, ""

def unified(old, new): return "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), "a/CLAUDE.md", "b/CLAUDE.md", n=0))

def git(root, *a):
    p = subprocess.run(["git", *a], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")

def free_branch(root, base):
    for i in range(1, 50):
        b = base if i == 1 else f"{base}-{i}"
        if git(root, "rev-parse", "--verify", "-q", "refs/heads/" + b)[0] != 0 and git(root, "ls-remote", "--exit-code", "--heads", "origin", b)[0] != 0: return b
    return base

def open_pr(root, branch, title, body):
    """-> True when the PR was opened (tools/file.py). Merging stays the owner's: the repo keeps auto-merge off for instruction-file changes."""
    return subprocess.run([sys.executable, "tools/file.py", "pr", "--path", "CLAUDE.md", "--head", branch, "--title", title, "--body", body], cwd=root).returncode == 0

def main(root=None, check=False, diff=False, undo=False, send=None, tmp=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = Path(root or Path(__file__).resolve().parents[2])   # #4100: the repo root from this file, not the current folder
    if not (root / "CLAUDE.md").exists() or not (root / ".git").exists(): print("Run this from the repo root (CLAUDE.md not found). Nothing changed."); return 1
    rc, out = (0, "") if (check or diff) else git(root, "fetch", "-q", "origin", "main")
    if rc: print(f"Cannot fetch main from GitHub: {out.strip()[:200]}. Nothing changed."); return 1
    rc, text = git(root, "show", "origin/main:CLAUDE.md")
    if rc: print("Cannot read CLAUDE.md on main. Nothing changed."); return 1
    if (RULE in text) != undo: print("Already done. Nothing changed." if not undo else "The rule is not on main: nothing to undo. Nothing changed."); return 0
    new, err = revert(text) if undo else apply(text)
    if err: print(err + ". Nothing changed."); return 1
    if diff: sys.stdout.write(unified(text, new)); return 0
    if check:
        print(f"CHECK: would back up main's CLAUDE.md outside the repo, {'take out' if undo else 'add'} the groomer rule ({len(text)} -> {len(new)} characters, cap {CAP}) on a new branch, "
              "commit, push and open the PR (you press Merge). Nothing changed."); return 0
    branch = free_branch(root, BASE + ("-undo" if undo else ""))
    tmp = Path(tmp or tempfile.mkdtemp(prefix="owner-4483-")); tmp.mkdir(parents=True, exist_ok=True)
    backup = tmp / "CLAUDE.md.bak-4483"; backup.write_text(text, encoding="utf-8", newline="\n"); print(f"Backup of main's CLAUDE.md: {backup}")
    title = ("Undo: " if undo else "") + TITLE
    wt = tmp / "wt"; rc, out = git(root, "worktree", "add", "-q", "-b", branch, str(wt), "origin/main")
    if rc: print(f"Cannot make the temporary worktree: {out.strip()[:200]}. Nothing changed."); return 1
    try:
        (wt / "CLAUDE.md").write_text(new, encoding="utf-8", newline="\n")
        for step in (("commit", "-q", "-am", title), ("push", "-q", "-u", "origin", branch)):
            rc, out = git(wt, *step)
            if rc:
                print(f"git {step[0]} failed: {out.strip()[:200]}\nUndo: git branch -D {branch}"); return 2
    finally: git(root, "worktree", "remove", "--force", str(wt))
    opened = (send or open_pr)(root, branch, title, BODY)
    if not opened: print(f"The branch {branch} is pushed, but opening the PR failed. Open it on GitHub, or undo: git push origin --delete {branch}"); return 2
    print(f"Done. PR opened from {branch}. Press Merge on it in GitHub (or say yes on its card) when the tests pass.")
    print(f"Undo (after the merge): run this file again with --undo. Before the merge: close the PR.")
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description="#4483 owner script: the groomer rule in CLAUDE.md", allow_abbrev=False)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    g.add_argument("--diff", action="store_true", help="print the exact change, change nothing")
    ap.add_argument("--undo", action="store_true", help="take the rule out again (its own PR)")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, diff=a.diff, undo=a.undo))
