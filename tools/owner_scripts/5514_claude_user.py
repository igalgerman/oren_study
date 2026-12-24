#!/usr/bin/env python3
"""#5514: give the factory's other machine this machine's Claude permission mode and rules, phone-push setting and user-level instructions.
Run on the old machine (the one that has them): python3 tools/owner_scripts/5514_claude_user.py [--check] [--undo] [--to NAME]
It goes over the `switch` link of the settings (tools/move/switch.py) and writes on the other machine: backup first (owner_backups/ in the private folder),
--check changes nothing, --undo puts back what the last run replaced. Nothing private is printed or committed. Agents do not run it."""
import argparse, json, os, subprocess, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent
sys.path.insert(0, str(HERE))
import _py

def load():
    """The other tool folders' modules, read after the flags are parsed: an unknown flag is exit 2 even where they are missing."""
    global CU, link, localcfg, scrub
    for d in ("setup", "runner"): sys.path.insert(0, str(TOOLS / d))
    import claude_user as CU, link, localcfg, scrub

def backups(): return scrub.HOME / "owner_backups"     # the private folder

def receive(check=False, undo=False):
    """The other machine's side: the payload on stdin, one JSON line back."""
    try: ok, lines = CU.undo(backups(), check) if undo else CU.apply(json.load(sys.stdin), backups(), check)
    except Exception as e: ok, lines = False, [f"{type(e).__name__} while writing the settings: look at them there and at {backups()}"]   # no text of the error: it may hold private text
    print(json.dumps({"ok": ok, "lines": lines})); return 0

def remote_argv(switch, flags):
    """The settings' `switch` command with this script and `flags` in place of `switch.py serve`, or None."""
    for i, part in enumerate(switch):
        if str(part).endswith("tools/move/switch.py"):
            return [*switch[:i], str(part).removesuffix("move/switch.py") + "owner_scripts/" + Path(__file__).name, *flags]

def main(check=False, undo=False, to=None, config=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 no answer: the other side's state is not known."""
    cfg = json.loads(Path(config).read_text(encoding="utf-8")) if config else localcfg.load(TOOLS / "runner")
    me, all_ = link.machines(cfg)
    others = [n for n in all_ if n != me and all_[n].get("switch")] if me else []
    name = to or (others[0] if len(others) == 1 else None)
    argv = remote_argv(all_[name]["switch"], ["--receive", *(["--check"] if check else []), *(["--undo"] if undo else [])]) if name in others else None
    if not argv:
        print("Which machine? The settings need this_machine and one [machines.<name>] with a `switch` command that runs tools/move/switch.py (or give --to NAME). Nothing changed."); return 1
    payload = {} if undo else CU.pick()
    if isinstance(payload, str): print(f"{payload}. Nothing changed."); return 1
    try: p = subprocess.run(list(map(str, argv)), input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    except (OSError, subprocess.TimeoutExpired): p = None
    try: answer = json.loads(p.stdout.strip().splitlines()[-1]); ok, lines = answer["ok"], answer["lines"]
    except (AttributeError, IndexError, ValueError, KeyError, TypeError):
        print(f"{name} did not answer. Look at it, then run again with --check (is its checkout up to date?)."); return 2
    for line in lines: print(f"{name}: {line}")
    if ok and not check and not undo and any(l.startswith("Backup:") for l in lines): print("Undo: " + _py.cmd(f"tools/owner_scripts/{Path(__file__).name} --undo"))
    return 0 if ok else 1

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--undo", action="store_true", help="put back what the last run replaced")
    ap.add_argument("--to", metavar="NAME", help="the other machine, when the settings name more than one")
    ap.add_argument("--receive", action="store_true", help="the other machine's side (used by this script itself)")
    ap.add_argument("--config", help=argparse.SUPPRESS)      # tests
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass
    a = parse(sys.argv[1:])
    if (os.environ.get("CLAUDECODE") or os.environ.get("OREN_ROLE")) and not a.check:
        print("This writes Claude's own settings: the owner runs it in a terminal, agents do not. Nothing changed."); sys.exit(1)
    try: load()
    except ModuleNotFoundError as e: print(f"This checkout lacks the module {e.name}. Nothing changed."); sys.exit(1)
    sys.exit(receive(a.check, a.undo) if a.receive else main(a.check, a.undo, a.to, a.config))
