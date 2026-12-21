# #4100 / #4113: the ONE start-up helper of every owner script (the leading _ keeps the flag test from running it as a script).
# begin(__file__) is the first line of each script's `if __name__ == "__main__":` block:
#  1. the repo root comes from the file's own location, never from the folder the owner happens to stand in: it moves there, so the one command works from any folder;
#  2. a HELD script (registry status "blocked", with its note = what holds it) refuses itself in every mode, --check included, and changes nothing.
import json, os, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

def held_reason(file, registry=None):
    """The note of the registry entry when this script file is held (status 'blocked'), else None. A missing or unreadable registry holds nothing."""
    try: reg = json.loads(Path(registry or HERE / "registry.json").read_text(encoding="utf-8"))["scripts"]
    except (OSError, ValueError, KeyError): return None
    e = next((x for x in reg if x.get("file") == Path(file).name), None)
    return (e.get("note") or "no reason written") if e and e.get("status") == "blocked" else None

def in_git_checkout(folder):
    return any((p / ".git").exists() for p in (Path(folder).resolve(), *Path(folder).resolve().parents))

def begin(file, registry=None, cwd_repo=False):
    """cwd_repo=True is for the scripts that repair THE CHECKOUT YOU STAND IN (1837, 2067, 1881: git rev-parse of the current folder is their design): they keep the current folder when it
    is inside a git checkout, and go to the script's repo only when you stand outside any repo."""
    try: src = Path(file).read_text(encoding="utf-8")
    except OSError: src = ""
    bad = [a for a in sys.argv[1:] if a.startswith("-") and a not in ("--check", "-h", "--help") and f'"{a}"' not in src and f"'{a}'" not in src]     # #4123: a flag the script itself does not name is unknown
    why = held_reason(file, registry)
    if why and bad: print(f"Unknown flag {bad[0]} (the script is also held: {why}). Nothing changed."); sys.exit(2)     # #4123: flags first (CLAUDE.md: unknown flag = exit 2), then the held check
    if why:
        print(f"HELD: {Path(file).name} is held: {why}. Refused. Nothing changed."); sys.exit(1)
    if not (cwd_repo and in_git_checkout(Path.cwd())): os.chdir(Path(file).resolve().parents[2])
