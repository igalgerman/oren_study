#!/usr/bin/env python3
"""Owner script (#796, #1486, #1673): make the local GAME checkout and point the runner at it. Agents' applier runs it (#2025).
Uses a clone of the game repo (`game_repo` in tools/runner/config.toml) that already stands next to this checkout under the repo's name (#6495);
else clones it to <checkout>-game. Then sets `game_checkout = "<that folder>"` at the TOP level of the untracked tools/runner/config.local.toml
(first line, so never inside a [section]) and moves a game_checkout line it finds inside a section.
Already done (folder is a git repo and the key is set at the top level, no other such line) = nothing to do.
Rules: backup of config.local.toml first (outside the repo, path printed); changes nothing if anything is unexpected (the folder exists but is not
a git repo, the key is set to another folder, the result would not parse, the clone fails); prints the undo.
  --check  = dry run: changes NOTHING (no clone, no file, no backup) and prints what it would do.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Run from the repo root: python3 tools/owner_scripts/796_game_checkout.py [--check]"""
import argparse, re, shutil, subprocess, sys, time, tomllib
from pathlib import Path

LOCAL = "tools/runner/config.local.toml"
KEYLINE = re.compile(r"^[ \t]*game_checkout[ \t]*=.*(?:\n|$)", re.M)

def others(d):
    """`d` without any game_checkout key, at any depth: what a rewrite must keep as it was."""
    return {k: others(v) for k, v in d.items() if k != "game_checkout"} if isinstance(d, dict) else d

def root_of(cwd=None):
    cwd = cwd or Path(__file__).resolve().parents[2]   # the repo root, not wherever the caller stands
    p = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    return Path(p.stdout.strip()) if p.returncode == 0 and p.stdout.strip() else None

def main(check=False, root=None, backup_dir=None, clone=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = Path(root) if root else root_of()
    if not root or not (root / "tools/runner/config.toml").is_file(): print("Run it in the repo folder. Nothing changed."); return 1
    sys.path.append(str(Path(__file__).resolve().parents[1] / "runner")); import repos
    repo = repos.load(root / "tools/runner/config.toml")["game"]   # the copy's repo, as mirror.py; projects.toml [project.game] is this repo until the cutover
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo): print("The runner config has no game_repo. Nothing changed."); return 1
    target = root.parent / (root.name + "-game"); loc = root / LOCAL
    have = root.parent / repo.split("/")[1]                      # #6495: one clone only
    if have != root and (have / ".git").exists():
        url = subprocess.run(["git", "-C", str(have), "remote", "get-url", "origin"], capture_output=True, text=True, encoding="utf-8").stdout.strip()
        if not re.search(rf"[/:]{re.escape(repo)}(\.git)?/?$", url): print(f"{have} is not a clone of {repo}. Nothing changed."); return 1
        target = have
    text = loc.read_text(encoding="utf-8") if loc.is_file() else ""
    try: old = tomllib.loads(text)
    except ValueError: old = None                                # e.g. the line twice in one section; the result below must parse
    top = (old or {}).get("game_checkout")
    lines = [m.group() for m in KEYLINE.finditer(text)]          # every game_checkout line, also one inside a section
    try: values = [tomllib.loads(l)["game_checkout"] for l in lines] + ([top] if top else [])
    except ValueError: print(f"A game_checkout line in {LOCAL} cannot be read. Nothing changed."); return 1
    other = next((v for v in values if Path(str(v)) != target), None)
    if other is not None: print(f"game_checkout is already set to another folder ({other}). Nothing changed."); return 1
    if target.exists() and not (target / ".git").exists(): print(f"{target} exists and is not a git repo. Nothing changed."); return 1
    misplaced = len(lines) - bool(top)
    have_dir, have_key = (target / ".git").exists(), bool(top) and not misplaced
    if have_dir and have_key: print("Already done: the game checkout exists and is set. Nothing changed."); return 0
    new = f'game_checkout = "{target.as_posix()}"\n' + KEYLINE.sub("", text)   # first line = top level, before any [section]
    try:
        got = tomllib.loads(new)
        if got.get("game_checkout") != target.as_posix() or (old is not None and others(got) != others(old)): raise ValueError("other settings would change")
    except ValueError as e: print(f"{LOCAL} with the setting does not parse as expected ({e}). Nothing changed."); return 1
    if check:
        steps = [] if have_dir else [f"clone {repo} to {target}"]
        if not have_key: steps.append(f"move the game_checkout line found inside a section to the top level of {LOCAL}" if misplaced else f"write game_checkout at the top level of {LOCAL}")
        print(f"CHECK: would {', and '.join(steps)}. Backup first. Nothing changed."); return 0
    bdir = Path(backup_dir) if backup_dir else root.parent / "owner_script_backups"
    bdir.mkdir(parents=True, exist_ok=True); bak = bdir / f"796_config_local_{int(time.time())}.toml"
    if loc.is_file(): shutil.copy2(loc, bak)
    print(f"Backup: {bak if loc.is_file() else '(no config.local.toml yet)'}")
    if not have_dir:
        if (clone or (lambda r, t: subprocess.run(["git", "clone", "-q", f"https://github.com/{r}.git", str(t)]).returncode))(repo, target) != 0:
            print("The clone failed; config.local.toml was not touched. Nothing to undo."); return 2
    loc.write_text(new, encoding="utf-8")
    print(f"Done. Undo: {f'copy the backup back over {LOCAL}' if text else f'delete {LOCAL}'}" + ("." if have_dir else f" and remove {target}."))
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
