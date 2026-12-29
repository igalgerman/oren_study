#!/usr/bin/env python3
"""#5285 owner-only script to propose direct Python launches for the Claude hooks."""
import argparse
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

SETTINGS = Path(".claude/settings.json")
BRANCH = "owner/5285-hook-python-start"
MARKER = "# owner-5285-direct-python"
PREFERRED = '"$HOME/miniforge3/python.exe"'
OLD_PREFIX = ('for P in python3 python "$HOME/miniforge3/python.exe"; do '
              '"$P" -c "" 2>/dev/null && break; done; ')
HOOKS = {"guard.py", "usage_record.py", "ask_gate.py", "tokens_gate.py"}


def hook_arg(script):
    return f'"$CLAUDE_PROJECT_DIR/.claude/hooks/{script}"'


def direct_command(argument, *, guard):
    failure = 'echo "BLOCKED: Claude could not run the Python guard." >&2; exit 2' if guard else 'exit 1'
    command = (
        f'P={PREFERRED}; if [ ! -f "$P" ]; then '
        'P=; for candidate in python3 python; do '
        'if "$candidate" -c "" 2>/dev/null; then P=$candidate; break; fi; done; '
        f'if [ -z "$P" ]; then {failure}; fi; fi; '
    )
    if guard:
        command += f'"$P" {argument}; case $? in 0) exit 0;; 2) exit 2;; *) {failure};; esac; '
    else:
        command += f'exec "$P" {argument}; '
    return command + MARKER


def plan(text):
    """Return updated settings, or None when every hook is already updated."""
    settings = json.loads(text)
    changed = False
    have_guard = False
    for event, groups in settings["hooks"].items():
        for group in groups:
            for hook in group["hooks"]:
                before = hook["command"]
                for script in HOOKS:
                    guard = event == "PreToolUse" and script == "guard.py"
                    after = direct_command(hook_arg(script), guard=guard)
                    if before in (OLD_PREFIX + '"$P" ' + hook_arg(script), after):
                        have_guard |= guard
                        if before != after:
                            hook["command"] = after
                            changed = True
                        break
                else:
                    raise ValueError(f"unrecognized hook command for {event}")
    if not have_guard:
        raise ValueError("the PreToolUse guard is missing")
    return json.dumps(settings, indent=2, ensure_ascii=False) + "\n" if changed else None


def benchmark(root):
    """Time shell dispatch plus Python startup, with an empty guard body."""
    if os.name == "nt":
        git_bash = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/bin/bash.exe"
        bash = str(git_bash) if git_bash.is_file() else shutil.which("bash")
    else:
        bash = shutil.which("bash")
    if not bash:
        raise ValueError("Bash is required to measure the hook")
    shell = [bash, "--noprofile", "--norc", "-c"]
    subprocess.run([*shell, f"test -f {PREFERRED}"], cwd=root, check=True, timeout=15)
    commands = (OLD_PREFIX + '"$P" -c ""', direct_command('-c ""', guard=True))
    samples = ([], [])
    for _ in range(10):
        for command, times in zip(commands, samples):
            start = time.perf_counter()
            subprocess.run([*shell, command], cwd=root, check=True, timeout=30)
            times.append(time.perf_counter() - start)
    return statistics.median(samples[0]), statistics.median(samples[1])


def main(check=False):
    """Read the current main settings, then back up and propose the change."""
    root = Path(__file__).resolve().parents[2]

    def run(*args, cwd=root, capture=False):
        result = subprocess.run(args, cwd=cwd, check=True, capture_output=capture)
        return result.stdout

    try:
        if not (root / ".git").exists():
            raise ValueError("a Git checkout is required")
        if not check:
            run("git", "fetch", "origin", "main")
        base = run("git", "rev-parse", "origin/main", capture=True).decode().strip()
        original = run("git", "show", f"{base}:{SETTINGS.as_posix()}", capture=True)
        updated = plan(original.decode("utf-8"))
        if updated is None:
            print("Already installed on main.")
            return 0
        if check:
            print("CHECK: would measure 10 runs per command, back up the settings, "
                  "open a settings PR and post the medians on #5285. Nothing changed.")
            return 0
        before, after = benchmark(root)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as error:
        print(f"Cannot prepare the settings change: {error}. Nothing changed in settings.")
        return 1

    verdict = "met" if after < 0.8 else "missed"
    timing = (f"#5285 hook startup, median of 10 runs each on the owner's PC with an empty guard body. "
              f"Before {before:.4f} s, after {after:.4f} s. The under-0.8 s target was {verdict}.")
    print(timing, flush=True)

    try:
        folder = Path(tempfile.mkdtemp(prefix="owner-5285-"))
        backup = folder / "settings.json.before"
        backup.write_bytes(original)
    except OSError as error:
        print(f"Cannot back up the settings: {error}. Nothing changed in settings.")
        return 1
    print(f"Backup saved at {backup}", flush=True)

    tree = folder / "worktree"
    try:
        run("git", "worktree", "add", "-b", BRANCH, str(tree), base)
        (tree / SETTINGS).write_bytes(updated.encode("utf-8"))
        run("git", "add", SETTINGS.as_posix(), cwd=tree)
        run("git", "commit", "-m", "Start hook Python directly (#5285)", cwd=tree)
        run("git", "worktree", "remove", str(tree))
        run("git", "push", "-u", "origin", BRANCH)
        run(sys.executable, "-B", "tools/file.py", "pr", "--wait", "--project", "infra",
            "--head", BRANCH, "--title", "Start hook Python directly (#5285)",
            "--body", f"Use the installed Miniforge Python directly and retain interpreter discovery on other machines.\n\n{timing}\n\nRefs #5285")
        run(sys.executable, "-B", "tools/file.py", "comment", "--wait", "--project", "infra",
            "--issue", "5285", "--body", timing)
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Stopped: {error}. If the PR opened, the undo below applies.")
        return 2
    finally:
        print("Undo: close the settings PR before merging, or revert its commit after merging.")
        print(f"The original settings are in {backup}. Worktree, if still present: {tree}")

    return 0


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--check", action="store_true", help="dry run with no writes")
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = parse(sys.argv[1:])
    try:
        import _start
        _start.begin(__file__)
    except ModuleNotFoundError:
        pass
    sys.exit(main(check=args.check))
