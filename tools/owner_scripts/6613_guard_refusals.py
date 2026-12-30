#!/usr/bin/env python3
"""#6613 owner-only proposal for command-guard refusals.

Run from any folder with --check for a read-only preview. The real run backs
up the guard outside the checkout and proposes one PR from a temporary
worktree. Undo before merge by closing that PR, or after merge by reverting it.
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

GUARD = ".claude/hooks/guard.py"
BRANCH = "owner/6613-guard-refusals"
TITLE = "Command guard: recognize a draft PR body file and bound whitespace scanning"
BODY = """Owner-run proposal for the command guard.

- #5918 and #6570: a draft REST create-PR request with a typed body file
  treats that file as Markdown, including references to workflow and merge
  files. Other API endpoints, request inputs and fields keep their checks.
  The plain gh pr create --body-file form already passes.
- #6513: a literal task-branch push already passes, including from main and
  before the reproduced draft request. No separate push exemption is added.
  The original refused command was unavailable.
- #5242: no exception for running a test that publishes. The command alone
  cannot establish that the test only targets an isolated temporary directory.
  The original refused command was unavailable.
- PR #6439 line 280: avoid retrying the display suffix pattern at every
  space in a run.
- PR #6439 line 317: leave edit-and-run checks in place. Strings extracted
  from an edit cannot prove what the resulting Python program does, including
  code already in the file.

The temporary-copy regression checks are in tools/test_owner_script_6613.py.
Keep #6613 open until the owner runs the script and this PR merges with
his recorded answer. Undo before merge by closing this PR. After merge,
revert the PR.

Refs #6613
"""

API_OLD = b'and any(MERGE_API.search(c) for c in api_files(tok)):'
API_ANCHOR = b"def api_files(tok):\n"
API_RULE = rb'''def draft_body_file(tok):
    """The one typed file in this exact draft-create request is PR text."""
    if len(tok) != 15 or tok[:2] != ["gh", "api"]:
        return False
    # The method pair may stand before or after the path.
    if tok[2] in ("-X", "--method"):
        method, path = tok[2:4], tok[4]
    else:
        path, method = tok[2], tok[3:5]
    if method not in (["-X", "POST"], ["--method", "POST"]):
        return False
    if not re.fullmatch(r"repos/[\w-][\w.-]*/[\w-][\w.-]*/pulls", path):
        return False
    expected = {
        ("-f", "title"): r"[^\r\n]+",
        ("-f", "head"): r"(?:lane|claude)/[\w.-]+",
        ("-f", "base"): r"(?:main|master)",
        ("-F", "draft"): r"true",
        ("-F", "body"): r"@(?:[A-Za-z]:)?/?[\w.-]+(?:/[\w.-]+)*\.md",
    }
    for flag, field in zip(tok[5::2], tok[6::2]):
        key, _, value = field.partition("=")
        pattern = expected.pop((flag, key), None)
        if not pattern or not re.fullmatch(pattern, value):
            return False
    return not expected


'''
SHOWN_OLD = rb'SHOWN = re.compile(r"(?:(?:[ \t]+2>&1)?'
SHOWN_NEW = rb'SHOWN = re.compile(r"(?<![ \t])(?:(?:[ \t]+2>&1)?'
API_NEW = b'and not draft_body_file(tok) ' + API_OLD


def updated_guard(original):
    """Construct the proposal in memory and refuse missing or partial edits."""
    newline = b"\r\n" if b"\r\n" in original else b"\n"
    anchor = API_ANCHOR.replace(b"\n", newline)
    rule = API_RULE.replace(b"\n", newline)
    if (original.count(rule + anchor) == original.count(API_NEW)
            == original.count(SHOWN_NEW) == 1 and SHOWN_OLD not in original):
        return original
    if (original.count(anchor) != 1 or original.count(API_OLD) != 1
            or original.count(SHOWN_OLD) != 1 or b"draft_body_file" in original
            or SHOWN_NEW in original):
        raise ValueError("the guard's API or display parser differs from the expected version")
    updated = original.replace(anchor, rule + anchor).replace(API_OLD, API_NEW)
    updated = updated.replace(SHOWN_OLD, SHOWN_NEW)
    compile(updated, GUARD, "exec")
    return updated


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True)


def main(check=False):
    """Return 0 on success, 1 before branch creation, or 2 after a partial run."""
    root = Path(__file__).resolve().parents[2]
    print(BODY)
    if not check and git(root, "fetch", "-q", "origin", "main").returncode:
        print("Cannot fetch origin/main. No proposal created.")
        return 1
    base = git(root, "rev-parse", "--verify", "origin/main")
    if base.returncode:
        print("Cannot resolve origin/main. No proposal created.")
        return 1
    revision = base.stdout.decode("ascii").strip()
    source = git(root, "show", f"{revision}:{GUARD}")
    if source.returncode:
        print("Cannot read the guard from origin/main. No proposal created.")
        return 1
    try:
        updated = updated_guard(source.stdout)
    except (SyntaxError, ValueError) as exc:
        print(f"{exc}. No proposal created.")
        return 1
    if updated == source.stdout:
        print("The proposal is already on main.")
        return 0
    local = git(root, "show-ref", "--verify", "--quiet", f"refs/heads/{BRANCH}")
    if local.returncode != 1:
        print(f"Cannot confirm {BRANCH} is absent locally. Check for an earlier run.")
        return 1
    if check:
        print(f"CHECK: would back up {GUARD} and propose a PR from {BRANCH}. No changes made.")
        return 0
    remote = git(root, "ls-remote", "--exit-code", "--heads", "origin", f"refs/heads/{BRANCH}")
    if remote.returncode != 2:
        print(f"Cannot confirm {BRANCH} is absent on origin. Check for an earlier run.")
        return 1
    temp_root = Path(tempfile.gettempdir()).resolve()
    if temp_root == root or root in temp_root.parents:
        print("The owner's backup folder must be outside the checkout. No proposal created.")
        return 1
    folder = Path(tempfile.mkdtemp(prefix="owner-6613-", dir=temp_root))
    backup = folder / "guard.py"
    backup.write_bytes(source.stdout)
    print(f"Backup: {backup}", flush=True)

    worktree = folder / "worktree"
    commands = (
        (root, ("worktree", "add", "-q", "--no-track", "-b", BRANCH, str(worktree), revision)),
        (worktree, ("add", "--", GUARD)),
        (worktree, ("commit", "-m", TITLE)),
        (worktree, ("push", "-u", "origin", BRANCH)),
    )
    for cwd, args in commands:
        if args[0] == "add":
            path = worktree / GUARD
            if path.is_symlink() or path.read_bytes() != source.stdout:
                print(f"Unexpected worktree copy at {path}. No guard edit applied.")
                return 2
            path.write_bytes(updated)
        result = git(cwd, *args)
        if result.returncode:
            print(result.stderr.decode("utf-8", "replace"))
            print(f"Stopped at {args[0]}. Inspect {worktree} and {BRANCH}. Backup: {backup}")
            return 2
    pr = subprocess.run(
        [sys.executable, "tools/file.py", "pr", "--wait", "--path", GUARD,
         "--head", BRANCH, "--title", TITLE, "--body", BODY],
        cwd=root,
    )
    if pr.returncode:
        print(f"PR creation failed. The proposal branch is {BRANCH} and the backup is {backup}.")
        return 2
    print("Undo before merge by closing the PR. After merge, revert the PR.")
    return 0


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    parser.add_argument("--check", action="store_true", help="preview without fetching or writing")
    return parser.parse_args(argv)


if __name__ == "__main__":
    import _start

    args = parse(sys.argv[1:])
    _start.begin(__file__)
    sys.exit(main(check=args.check))
