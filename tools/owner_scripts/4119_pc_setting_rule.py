#!/usr/bin/env python3
"""#4119 owner script (run by the owner, never by agents): puts the PC-setting class into the 'Owner scripts' line of CLAUDE.md ON MAIN. Today that line says scripts that
"change settings" are never auto-run, which also forbids what the owner allowed on 14 Dec 2026 (chat yes, relayed by the inspector): agents may run an owner script that ONLY
changes a PC setting (one key of the local runner config, or one of our own Windows scheduled tasks), after an independent reviewer approves, through tools/runner/script_gate.py
(registry kind `pc-setting`; pc_setting.py allows only three reviewed scripts under tools/owner_scripts/, pinned by file hash). The line now says "Claude settings" for the never-list and names the class; keys, permissions, privacy, deletes, money
and instruction text stay owner-only. CLAUDE.md is near its size cap: a few words are shortened in the same line so the result is at most 10500 characters, else Nothing changed.
It never touches your working copy: it takes CLAUDE.md from origin/main, changes it in a temporary git worktree on branch owner/4119-claude-md, commits, pushes and opens
the PR (tools/file.py pr); you press Merge. Backup first: main's CLAUDE.md is copied OUTSIDE the repo (path printed).
Changes NOTHING when: main already has the rule, or an expected sentence is not there exactly once.
Undo: before the merge close the PR and delete its branch; after the merge revert its commit.
  --check  = dry run: changes nothing, prints what it would do.   --diff = prints the exact change as a unified diff, changes nothing.
Run from the repo root: python3 tools/owner_scripts/4119_pc_setting_rule.py [--check|--diff]   (any other flag stops with exit 2)"""
import argparse, difflib, importlib.util, shutil, subprocess, sys, tempfile
from pathlib import Path

BASE = "owner/4119-claude-md"
CAP = 10500
NAMES = ("tools/owner_scripts/registry.json", "tools/owner_scripts/registry/<id>.json")   # #5542: old, new registry name
REPO = (   # (old, new), each exactly once on main
    ("not steps (#1486): the script backs up first,", "not steps (#1486): it backs up first,"),
    ("copy `tools/owner_scripts/TEMPLATE.py` (#1673) and register it in `tools/owner_scripts/registry.json` in the same PR (Acceptance line; CI checks, #2547).",
     "copy `tools/owner_scripts/TEMPLATE.py` (#1673), register it in `tools/owner_scripts/registry/<id>.json` (Acceptance line; CI #2547)."),
    ("Agents run it only via `tools/runner/script_gate.py` after an independent Opus approver approves (#2422); else it stays an owner to-do card.",
     "Agents run it only via `script_gate.py` after an independent Opus approver (#2422); else an owner to-do card."),
    ("Scripts that show a secret, change settings or a rule's meaning, or touch money, privacy, deletes or force pushes are never auto-run; wording-only instruction edits run via `wording_gate.py` (reviewer approves the diff + owner's chat yes, #4112).",
     "Scripts that show a secret, change Claude settings or a rule's meaning, or touch money, privacy, deletes or force pushes are never auto-run (kind `pc-setting`, #4119, is none of these: a local runner key or own Windows task); wording-only edits run via `wording_gate.py` (reviewer + owner's chat yes on the diff, #4112)."),
    ("that command and a done check.", "that command + a done check."),
)
MARK = REPO[3][1]      # the exact new rule sentence: the done-marker here AND the pc_setting.RULE_MARK the gate looks for in CLAUDE.md on main
TITLE = "CLAUDE.md: agents may run PC-setting owner scripts (local runner config key, our own Windows task) after review (#4119)"
BODY = ("Owner script `tools/owner_scripts/4119_pc_setting_rule.py`: the 'Owner scripts' line of CLAUDE.md names the PC-setting class "
        "(registry kind `pc-setting`, tools/runner/pc_setting.py): only three reviewed scripts under tools/owner_scripts/, each pinned by its file hash, may auto-run; any other file or changed byte is refused. Hard stops unchanged. Undo: close this PR, or revert it after the merge.")

def apply(text):
    """-> (new text, error). Error = '' when every old sentence is there exactly once and the result fits the cap."""
    pairs = []
    for old, repl in REPO:
        forms = dict.fromkeys((old, old.replace(*NAMES)))   # #5542: the registry sentence may hold the old or the new registry name
        n = sum(text.count(f) for f in forms)
        if n != 1: return text, f"a sentence expected in CLAUDE.md is there {n} times (need exactly 1): '{old[:60]}...'"
        pairs.append((next(f for f in forms if f in text), repl))
    new = text
    for old, repl in pairs: new = new.replace(old, repl)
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
    tmp = Path(tmp or tempfile.mkdtemp(prefix="owner-4119-")); tmp.mkdir(parents=True, exist_ok=True)
    backup = tmp / "CLAUDE.md.bak-4119"; backup.write_text(text, encoding="utf-8", newline="\n"); print(f"Backup of main's CLAUDE.md: {backup}")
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
    ap = argparse.ArgumentParser(description="#4119 owner script", allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--diff", action="store_true", help="print the exact change as a unified diff, change nothing")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    a = parse(sys.argv[1:]); sys.exit(main(check=a.check, diff=a.diff))
