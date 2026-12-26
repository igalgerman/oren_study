#!/usr/bin/env python3
"""Owner script (#5061): who does the worker, reviewer and tester steps: the provider router (Claude + Codex, with fallback) or Claude only, as before.
Sets [role_routing] in the untracked tools/runner/config.local.toml. No flags = the workers go to the router; reviews and tests stay on Claude.
  --on worker reviewer tester   the roles that go to the router (the others go back to "claude")
  --off                         every role back to "claude" (the old rules)
  --check                       dry run: changes NOTHING and prints what it would do
Backup first (outside the repo, path printed); changes nothing if the file is unexpected; reads it back before it says Done; prints the undo.
Once the owner's own file is there (#6177, 6177_role_switch.py: every step, any tool), that file decides and this script changes nothing.
Any other flag stops with an error and exit code 2 before any change. The next start of a task uses it; running tasks are not touched."""
import argparse, sys, time, tomllib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py

ROLES, TABLE = ("worker", "reviewer", "tester"), "role_routing"
OWNER_FILE = "/etc/factory-routing.toml"      # localcfg.OWNER_FILE

def edit(text, want):
    """Pure: the file text with the whole [role_routing] table replaced (or added at the end); every other line stays."""
    out, inside = [], False
    for l in text.split("\n"):
        if l.strip().startswith("["): inside = l.split("#")[0].strip() == f"[{TABLE}]"
        if not inside: out.append(l)
    body = "\n".join(out).rstrip("\n")
    return (body + "\n\n" if body.strip() else "") + f"[{TABLE}]\n" + "".join(f'{r} = "{want[r]}"\n' for r in ROLES)

def main(on=("worker",), check=False, root=None, backup_dir=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    loc = Path(root or _py.main_checkout()) / "tools" / "runner" / "config.local.toml"
    if not (loc.parent / "localcfg.py").is_file(): print(f"{loc.parent} is not the runner folder. Nothing changed."); return 1
    if Path(OWNER_FILE).exists(): print(f"Already done: the owner's own file {OWNER_FILE} decides every step (change it with 6177_role_switch.py). Nothing changed."); return 0
    want = {r: "router" if r in on else "claude" for r in ROLES}
    old_b = loc.read_bytes() if loc.is_file() else None
    try: old = tomllib.loads(old_b.decode("utf-8")) if old_b is not None else {}
    except ValueError as e: print(f"config.local.toml does not parse ({e}). Nothing changed."); return 1
    if TABLE in old and not isinstance(old[TABLE], dict): print(f"{TABLE} in config.local.toml is not a table. Nothing changed."); return 1
    say = ", ".join(f"{r}: {want[r]}" for r in ROLES)
    if old.get(TABLE) == want: print(f"Already done ({say}). Nothing changed."); return 0
    new = edit((old_b or b"").decode("utf-8").replace("\r\n", "\n"), want)
    try: got = tomllib.loads(new)
    except ValueError: got = {}
    if got != {**old, TABLE: want}: print("The changed file would not read as expected. Nothing changed."); return 1
    if check: print(f"CHECK: would back up {loc} and set {say}. Nothing changed."); return 0
    bak = Path(backup_dir or Path.home() / "factory_backups" / f"5061-{time.strftime('%Y%m%d-%H%M%S')}"); bak.mkdir(parents=True, exist_ok=True)
    if old_b is not None: (bak / loc.name).write_bytes(old_b)
    print(f"Backup: {bak}" + ("" if old_b is not None else " (there was no config.local.toml)"))
    try:
        loc.write_text(new, encoding="utf-8", newline="\n")
        if tomllib.loads(loc.read_text(encoding="utf-8")) != got: raise ValueError("the file does not read back as written")
    except (OSError, ValueError) as e:
        try:
            if old_b is not None: loc.write_bytes(old_b)
            else: loc.unlink(missing_ok=True)
        except OSError: print(f"Stopped half-way ({e}). Undo: copy {bak / loc.name} over {loc}"); return 2
        print(f"Stopped ({e}); your file is restored. Nothing changed."); return 1
    print(f"Done: {say}. Undo: {_py.cmd('tools/owner_scripts/5061_role_routing.py --off')}"); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--on", nargs="+", choices=ROLES, default=["worker"], help="the roles that go to the router")
    g.add_argument("--off", action="store_true", help="every role back to Claude only")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100, #4113
    except ModuleNotFoundError: pass
    a = parse(sys.argv[1:]); sys.exit(main(on=() if a.off else tuple(a.on), check=a.check))
