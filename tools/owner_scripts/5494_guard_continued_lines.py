#!/usr/bin/env python3
"""#5494 owner script (agents never run it: it changes the command guard): the guard also judges a command that continues on the next line as ONE command.
ALREADY DONE: PR 6262 (the run of 5449_guard_fixes.py) delivered this change to main. Nothing is left to run; on main this script only says so and changes nothing.
What it did on a main without the change: it opens ONE PR on GitHub. Before it, the guard cut at every new line, so a protected push target, a force flag or a merge word on a continued line was not refused.
What changes in .claude/hooks/guard.py (its test rows go into tools/runner/test_guard.py):
  - next to the text as written, the guard judges the same text with its continued lines joined: a backslash (bash) or a backtick (PowerShell) at the end of a line, LF and CRLF.
  It only adds text to judge, so nothing that is refused today becomes allowed.
It builds on the #5449 fixes and changes nothing when they are not on main.
It never touches your working copy: it takes both files from origin/main and works in a temporary git worktree on the branch owner/5494-guard-continued-lines, commits, pushes and opens the PR.
The guard changes only when you merge that PR.
Backup first: both files as they are on main, OUTSIDE the repo (your temp folder; the path is printed).
Changes NOTHING when: main already has it, the #5449 fixes are not on main, a file is not as expected, or that branch already exists.
Undo: before the merge, close the PR (the branch delete command is printed); after the merge, revert its commit.
Known limit: a command that mixes LF and CRLF line ends can hide a continued line.
Run from any folder: python3 tools/owner_scripts/5494_guard_continued_lines.py   (--check only prints what it would do; any other flag stops with exit 2)"""
import argparse, subprocess, sys, tempfile
from pathlib import Path

GUARD, GUARD_TEST = ".claude/hooks/guard.py", "tools/runner/test_guard.py"
BRANCH = "owner/5494-guard-continued-lines"
TITLE = "Command guard: a continued line is judged with its command, by the owner's script (#5494)"
BODY = ("Opened by the owner's run of `tools/owner_scripts/5494_guard_continued_lines.py` (#5494). The guard also judges a command with its continued lines joined "
        "(backslash and PowerShell backtick), next to the text as written.\n\n"
        "Test: `tools/runner/test_guard.py` (CI). Undo: close this PR, or revert it after the merge.\n\n"
        "Fixes #5494")

# ---------- the new guard code ----------
BLOCK = r'''# ---------- #5494: a command that continues on the next line ----------
CONTINUED = [re.compile(rf"(?<!{c})((?:{c}{c})*){c}\r?\n") for c in (r"\\", "`")]          # bash, PowerShell; an even number of them is the character itself, not a continuation

def joined(cmd):
    """-> the texts to judge next to `cmd` as written: its continued lines joined. One shell at a time: a backtick that ends a line in bash closes a substitution.
    A line with a `#` may be a comment, which does not continue: then what follows it is also judged as its own command."""
    out = []
    for rx in CONTINUED:
        if not rx.search(cmd): continue
        out.append(rx.sub(r"\1", cmd))
        for m in rx.finditer(cmd):
            if "#" in cmd[cmd.rfind("\n", 0, m.start()) + 1:m.start()]:
                run, i = "", m.end()
                while (n := rx.search(cmd, i)) and "\n" not in cmd[i:n.start()]: run += cmd[i:n.start()] + n[1]; i = n.end()
                out.append(run + cmd[i:].split("\n", 1)[0])
    return out

'''

# ---------- its test rows (they join the lists of test_guard.py; `~` = the line is cut here) ----------
ROWS = r'''# ---------- #5494: a refused step written over continued lines, and lane pushes that stay allowed ----------
_BASH, _PS = ("\\\n", "\\\r\n"), ("`\n", "`\r\n")
BYPASS += [c.replace("~", cut) for cut in _BASH + _PS for c in (
    # the protected target, the force flag and the merge command on the next line
    "git push origin ~main", "git push origin ~  HEAD:main", "git push ~  -u ~  origin ~  main", "git push origin lane/1 ~main", "cd x && ~git push origin ~main",
    "git push origin lane/1 ~--force", "git push ~origin lane/1 ~-f", "git push origin ~+lane/1", "git push origin lane/1 ~--no-verify",
    "gh pr ~merge 5", "gh ~pr ~merge 5 ~--squash", "gh api repos/a/b/pulls/5/merge ~-X PUT", "gh api -X PUT ~repos/a/b/pulls/5/merge",
    # inside another shell or an inline script
    "python3 -c \"import os;os.system('git push origin ~main')\"", "python3 -c \"import os;os.system('git push origin lane/1 ~--force')\"",
    # a comment does not continue: the command starts on the line after it
    "# note ~git push origin ~main", "echo a # note ~git push -o ' #' origin ~main", "# note ~git push origin lane/1 ~--force", "# note ~gh pr ~merge 5",
    # the lines joined must not hide a command: a heredoc that ends on the joined line
    "cat > x.md <<'EOF'\nx~EOF\ngit push origin ~main\nEOF",
)] + [c.replace("~", cut) for cut in _BASH for c in (
    "bash -c 'git push origin ~main'", "git push origin ma~in", "X=`git push origin ~main`\necho x", "echo `date`\ngit push origin ~main", "echo a\\\\\ngit push origin ~main",
)]
OK_STILL += [c.replace("~", cut) for cut in _BASH + _PS for c in (
    "git push ~-u origin lane/5494", "git push -u origin ~lane/5494", "git push ~  -u ~  origin ~  HEAD:claude/x", "git commit -m x && ~git push -u origin lane/5494",
    "gh pr create ~--base main ~--head lane/5494 ~--title t", "git push -u origin lane/5494 && ~gh pr create --draft ~--base main", "gh api repos/a/b/pulls/5 ~--jq .auto_merge",
    # #5118 also holds for the joined text: a later command's -f or `main` is not the push's
    "python3 -c 'print(1)' && git push -u origin ~lane/5494 && gh api ~-X POST repos/a/b/pulls ~-f title=x", "python3 -c 'print(1)' && git push -u origin ~lane/5494 && git fetch origin ~main",
)] + ["echo a\\\\\nmain", "git push origin lane/5494\\\\\nmain"]
'''

# file -> [(the text expected exactly once, the text that takes its place)]. The text #5449 added stays in one piece, so its own script still sees it as done.
NEEDS = "    if not depth: cmd = drop_lane_push(drop_data_heredoc(cmd))          # #5449: only on the command as it was typed\n"
_CHECK = "def check(cmd, branch=current_branch, depth=0):\n"
_NOTE = "          # a `$(...)`, a subshell, a process substitution, backticks: their inside is a command too\n"
_EXPAND = r'''re.sub(r"\$\(|<\(|>\(|[()`]", ";", '''
_HEAD = "# ---------- #5449: false stops that pass now"
_COMBINED_JOIN = "    texts = [cmd] + [drop_lane_push(t if depth else drop_comment_post(t)) for t in joined(cmd)]          # #5494\n"
EDITS = {
    GUARD: [(_CHECK, BLOCK + _CHECK),
            ("    expanded = " + _EXPAND + "cmd)" + _NOTE + "    for text in dict.fromkeys((cmd, expanded)):\n",
             "    texts = [cmd] + [drop_lane_push(t) for t in joined(cmd)]          # #5494\n"
             "    expanded = [" + _EXPAND + "t) for t in texts]" + _NOTE + "    for text in dict.fromkeys(texts + expanded):\n")],
    GUARD_TEST: [(_HEAD, ROWS + _HEAD)],
}

def plan(files):
    """files: {path: text or None} -> ('done', None), ('change', {path: new text}) or (why it is not as expected, None)."""
    guard = files.get(GUARD) or ""
    tests = files.get(GUARD_TEST) or ""
    if _COMBINED_JOIN in guard and "def joined(cmd):\n" in guard and ROWS in tests:
        return "done", None
    if NEEDS not in guard: return "the guard fixes of #5449 are not in (run 5449_guard_fixes.py and merge its PR first)", None
    if all(files.get(f) and all(new in files[f] for _, new in ed) for f, ed in EDITS.items()): return "done", None
    out = {}
    for f, ed in EDITS.items():
        text = files.get(f)
        if not text: return f"{f} is missing", None
        for old, new in ed:
            if new in text or text.count(old) != 1: return f"{f} is not as expected near: {old.strip().splitlines()[0][:70]}", None
            text = text.replace(old, new)
        out[f] = text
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
    if status == "done": print("Already done: the guard on main judges continued lines (PR 6262). Nothing changed."); return 0
    if status != "change": print(f"Not as expected on main: {status}. Nothing changed."); return 1
    if git(root, "rev-parse", "--verify", "-q", "refs/heads/" + BRANCH)[0] == 0 or git(root, "ls-remote", "--exit-code", "--heads", "origin", BRANCH)[0] != 2:
        print(f"The branch {BRANCH} already exists (an earlier run?), or GitHub did not answer: look for its PR. Nothing changed."); return 1
    if check:
        print(f"CHECK: would back up {' and '.join(EDITS)} outside the repo, change them on the new branch {BRANCH} in a temporary worktree, commit, push and open one PR. Nothing changed."); return 0
    tmp = Path(tmp or tempfile.mkdtemp(prefix="owner-5494-")); tmp.mkdir(parents=True, exist_ok=True)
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
