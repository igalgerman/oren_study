#!/usr/bin/env python3
"""#5787 owner script (agents never run it: it changes the command guard): allows quoted HTML document heredocs outside the checkout, as ONE PR.
It never touches your working copy: it takes the guard from origin/main and works in a temporary git worktree on the branch owner/5787-guard-html, commits, pushes and opens the PR.
The guard changes only when that PR is merged.
Backup first: the guard as it is on main, OUTSIDE the repo (your temp folder; the path is printed).
Changes NOTHING when: main already has the rule, the guard is not as expected, or that branch already exists.
Undo: before the merge, --undo deletes the branch this script made (that closes its PR), only if nobody added to it; after the merge, revert its commit.
Run from any folder: python3 tools/owner_scripts/5787_guard_html.py   (--check only prints what it would do; any other flag than --check and --undo stops with exit 2)"""
import argparse, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print

GUARD = ".claude/hooks/guard.py"
SCRIPT = "tools/owner_scripts/5787_guard_html.py"
BRANCH = "owner/5787-guard-html"
TITLE = "Command guard: an HTML document outside the repo is text, by the owner's script (#5787)"
BODY = ("Opened by the owner's run of `tools/owner_scripts/5787_guard_html.py` (#5787).\n\n"
        "- Passes now: a quoted heredoc that writes an `.html` document to an absolute path outside the checkout.\n"
        "- Real redirects into a hook file, a page inside the repo and a page that is run stay refused.\n\n"
        "Test: `tools/runner/test_guard_html.py` (CI). Undo: close this PR, or revert it after the merge.\n\n"
        "Refs #5787")

OLD = b'    elif last == "cat": ok = TO_DOC.fullmatch(redirect[0]) and not tail.strip(" \\t") if redirect else TO_DOC.fullmatch(tail)   # #5874: `cat > run.sh<<\'EOF\'.md` writes run.sh\n'
NEW = rb'''    elif last == "cat":
        # #5874: nothing may be glued to the heredoc marker after a redirect.
        if redirect and tail.strip(" \t"):
            ok = False
        else:
            destination = redirect[0] if redirect else tail
            ok = TO_DOC.fullmatch(destination) or outside_html_document(destination)
'''
HTML_RULE = rb'''HTML_DOCUMENT = re.compile(r"[ \t]*>>?[ \t]*(/(?:(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*)/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*\.html)[ \t]*")


def outside_html_document(redirect):
    """#5787: accept a single literal absolute HTML destination outside the checkout."""
    match = HTML_DOCUMENT.fullmatch(redirect)
    if not match:
        return False
    try:
        path = Path(os.path.abspath(match[1]))
        resolved = path.resolve()
        root = Path(__file__).resolve().parents[2]
        if resolved != path or root == resolved or root in resolved.parents:
            return False
        # Existing aliases and non-regular files are outside this exception.
        if path.exists():
            return path.is_file() and path.stat().st_nlink == 1
        return True
    except (OSError, RuntimeError, ValueError):
        return False


'''
ANCHOR = b"def drop_data_heredoc(cmd):\n"


def updated_guard(original):
    """Return edited bytes (the same bytes when the rule is in), or raise if the parser differs from the expected version."""
    newline = b"\r\n" if b"\r\n" in original else b"\n"
    old, new, rule, anchor = (
        block.replace(b"\n", newline) for block in (OLD, NEW, HTML_RULE, ANCHOR)
    )
    if original.count(rule) == original.count(new) == original.count(anchor) == 1 and old not in original:
        return original
    if (original.count(old) != 1 or original.count(anchor) != 1
            or new in original or b"HTML_DOCUMENT" in original or b"outside_html_document" in original):
        raise ValueError("the guard's heredoc parser differs from the expected version")
    updated = original.replace(anchor, rule + anchor).replace(old, new)
    compile(updated, GUARD, "exec")
    return updated


def git(root, *a):
    """-> (exit code, stdout as bytes, short stderr)."""
    p = subprocess.run(["git", *a], cwd=root, capture_output=True)
    return p.returncode, p.stdout, p.stderr.decode("utf-8", "replace").strip()[:300]


def guard_at(root, rev):
    rc, out, _ = git(root, "show", f"{rev}:{GUARD}")
    return out if rc == 0 else None


def plan(original):
    """original: the guard bytes or None -> ('done', None), ('change', new bytes) or (why it is not as expected, None)."""
    if not original: return f"{GUARD} is missing", None
    try: updated = updated_guard(original)
    except (SyntaxError, ValueError) as exc: return str(exc), None
    return ("done", None) if updated == original else ("change", updated)


def default_pr(root, branch):
    return subprocess.run([sys.executable, "tools/file.py", "pr", "--wait", "--path", GUARD, "--head", branch, "--title", TITLE, "--body", BODY], cwd=root).returncode


def main(check=False, root=None, tmp=None, open_pr=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = Path(root or Path(__file__).resolve().parents[2])   # #4100: the repo root from this file, not the current folder
    if check: print("CHECK (dry run): reads the local copy of origin/main (no fetch).")
    else:
        rc, _, err = git(root, "fetch", "-q", "origin", "main")
        if rc: print(f"Cannot fetch main from GitHub: {err}. Nothing changed."); return 1
    original = guard_at(root, "origin/main")
    status, new = plan(original)
    if status == "done": print("The HTML heredoc rule is already on main. Nothing changed."); return 0
    if status != "change": print(f"Not as expected on main: {status}. Nothing changed."); return 1
    if git(root, "rev-parse", "--verify", "-q", "refs/heads/" + BRANCH)[0] == 0 or git(root, "ls-remote", "--exit-code", "--heads", "origin", BRANCH)[0] != 2:
        print(f"The branch {BRANCH} already exists (an earlier run?), or GitHub did not answer: look for its PR. Nothing changed."); return 1
    if check:
        print(f"CHECK: would back up the guard outside the repo, change {GUARD} on the new branch {BRANCH} in a temporary worktree, commit, push and open one PR. Nothing changed."); return 0
    tmp = Path(tmp or tempfile.mkdtemp(prefix="owner-5787-")); tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "guard.py").write_bytes(original)
    print(f"Backup of the guard as it is on main: {tmp}")
    wt, undo_line = tmp / "wt", "Undo: " + _py.cmd(f"{SCRIPT} --undo")
    empty = f"Undo: git branch -D {BRANCH}"          # before the commit: --undo deletes only a branch that holds the script's commit
    rc, _, err = git(root, "worktree", "add", "-q", "--no-track", "-b", BRANCH, str(wt), "origin/main")
    if rc: print(f"Cannot make the temporary worktree: {err}. {empty} (if it was made)."); return 2
    try:
        (wt / GUARD).write_bytes(new)
        for step in (("add", GUARD), ("commit", "-q", "-m", TITLE), ("push", "-q", "-u", "origin", BRANCH)):
            rc, _, err = git(wt, *step)
            if rc: print(f"git {step[0]} failed: {err}\n{undo_line if step[0] == 'push' else empty}"); return 2
    finally: git(root, "worktree", "remove", "--force", str(wt))
    if (open_pr or default_pr)(root, BRANCH):
        print(f"The branch {BRANCH} is pushed, but the PR did not open. Open it on GitHub. {undo_line}"); return 2
    print(f"Done: one PR is open from {BRANCH}. The guard changes only when that PR is merged.\n{undo_line} (after the merge: revert it).")
    return 0


def undo(root=None):
    """Deletes the branch this script made, here and on GitHub (GitHub then closes its PR). -> 0 done, 1 nothing changed (a reason is printed), 2 stopped half-way."""
    root, here, there = Path(root or Path(__file__).resolve().parents[2]), "refs/heads/" + BRANCH, "refs/undo/5787"
    rc, _, err = git(root, "fetch", "-q", "origin", "main")
    if rc: print(f"Cannot fetch main from GitHub: {err}. Nothing changed."); return 1
    if plan(guard_at(root, "origin/main"))[0] == "done": print("The PR is merged: revert it on GitHub (the Revert button of the PR). Nothing changed."); return 1
    git(root, "update-ref", "-d", there)          # left by a run that was cut off
    on_hub = git(root, "ls-remote", "--exit-code", "--heads", "origin", here)[0]
    if on_hub not in (0, 2) or (on_hub == 0 and git(root, "fetch", "-q", "origin", f"{here}:{there}")[0]): print("GitHub did not answer. Nothing changed."); return 1
    tips = ([there] if on_hub == 0 else []) + ([here] if git(root, "rev-parse", "--verify", "-q", here)[0] == 0 else [])
    try:
        if not tips: print(f"There is no branch {BRANCH}. Nothing changed."); return 1
        for t in tips:      # exactly one commit on top of main, and in it exactly what this script writes
            made = plan(guard_at(root, f"{t}~1"))[1]
            if (len(git(root, "log", "--format=%s", f"origin/main..{t}")[1].splitlines()) != 1 or not made
                    or git(root, "diff", "--name-only", f"{t}~1", t)[1].split() != [GUARD.encode()] or guard_at(root, t) != made):
                print(f"{BRANCH} holds more than this script made. Nothing changed."); return 1
        if on_hub == 0:
            rc, _, err = git(root, "push", "-q", "origin", "--delete", BRANCH)
            if rc: print(f"Cannot delete the branch on GitHub: {err}. Nothing changed."); return 1
        if here in tips:
            rc, _, err = git(root, "branch", "-q", "-D", BRANCH)
            if rc: print(f"Deleted on GitHub, but not here: {err}. By hand: git branch -D {BRANCH}"); return 2
    finally: git(root, "update-ref", "-d", there)
    print(f"Undone: the branch {BRANCH} is deleted, and GitHub closes its PR. To make it again, run the script again."); return 0


def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--undo", action="store_true", help="before the merge: delete the branch this script made (closes its PR)")
    a = ap.parse_args(argv)
    if a.check and a.undo: ap.error("--check and --undo do not go together")
    return a


if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file; #4113: a held script refuses
    except ModuleNotFoundError: pass
    args = parse(sys.argv[1:])
    sys.exit(undo() if args.undo else main(check=args.check))
