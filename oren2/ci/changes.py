#!/usr/bin/env python3
"""#845: does this PR touch game files? tests.yml runs the 6 game test shards only when it does (a tools-only or docs-only PR skips them).
Game = everything under oren2/, tools/console/ (bundled into the worker by make_worker.py), .gitattributes, the shared actions (.github/actions/) and every workflow except the INFRA ones below
(deploy.yml is read by a shard suite; tests.yml, game-only.yml, preview.yml, kidname.yml drive the shards). Safe by default: a new
workflow counts as game, an empty or failed diff counts as game, and a push to main always runs everything.
Usage (tests.yml `changes` job): EVENT=<github.event_name> BASE_REF=<github.base_ref> GITHUB_OUTPUT=<file> python3 oren2/ci/changes.py
Stdlib only; lives in the game tree so a game-only checkout (#794) has it too."""
import os, subprocess

INFRA_WORKFLOWS = {".github/workflows/cloud-trigger.yml"}   # fires the cloud sessions, no game file
GAME_PREFIXES = ("oren2/", "tools/console/", ".github/actions/", ".github/workflows/")   # tools/console/: make_worker.py bundles it into the worker the shards test
GAME_FILES = {".gitattributes"}

def is_game(path):
    p = path.strip()
    if p in INFRA_WORKFLOWS: return False
    return p in GAME_FILES or p.startswith(GAME_PREFIXES)

def classify(paths):
    """True = run the shards. An empty list means 'unknown': run them."""
    paths = [p for p in paths if p.strip()]
    return not paths or any(is_game(p) for p in paths)

def changed_files(base_ref):
    r = subprocess.run(["git", "diff", "--name-only", f"origin/{base_ref}...HEAD"], capture_output=True, text=True)
    return r.stdout.splitlines() if r.returncode == 0 else None

def main():
    event, base = os.environ.get("EVENT", ""), os.environ.get("BASE_REF", "main")
    if event != "pull_request": game = True                  # push to main (and anything else): everything runs
    else:
        files = changed_files(base)
        game = True if files is None else classify(files)    # git failed: run everything
    line = f"game={'true' if game else 'false'}"
    print(line)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f: f.write(line + "\n")

if __name__ == "__main__":
    main()
