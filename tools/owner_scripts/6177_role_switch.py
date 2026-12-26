#!/usr/bin/env python3
"""Owner script (#6177): which tool runs each step of the factory. Only the owner can change it: it writes /etc/factory-routing.toml, a file of root that the factory reads last.
Run as root, from the PC (PowerShell):  ssh -t root@factory python3 -B ~factory/factory/a/tools/owner_scripts/6177_role_switch.py worker=codex
  <step>=<value> ...   one or more steps: inspector orchestrator inbox executor worker reviewer tester approver groomer checkers
                       values: claude | codex | codex:<model> | codex:<model>:<effort> | claude:<model> | router (worker, reviewer, tester: the table and the grades decide)
  (nothing)            shows the value of every step
  --check              dry run: asks everything a real run asks and changes NOTHING
  --undo               puts back the values from before the last change
Today inspector, orchestrator, inbox and executor are refused on codex (role_switch.held), and approver, groomer and checkers too (#6180).
A step goes to a tool only when the same hard stops as on Claude hold there; if not, nothing changes and what is missing is printed. Back to claude always works.
A running role moves by itself at its next quiet moment, through its normal hand-off; a task that runs is not touched. When the tool cannot run, Claude does the step.
Any other flag stops with exit code 2 before any change. Test: tools/test_owner_script_6177.py"""
import argparse, os, subprocess, sys, tempfile, tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNNER = HERE.parent / "runner"
sys.path.insert(0, str(RUNNER))
try: import localcfg, role_switch as S
except ModuleNotFoundError: localcfg = S = None      # not a checkout of the factory: main says so

FACTORY = "factory"
ONE = f"ssh -t root@factory python3 -B ~factory/factory/a/tools/owner_scripts/{Path(__file__).name}"
HEAD = "# Which tool runs each step (#6177). Only the owner changes this file, with tools/owner_scripts/6177_role_switch.py.\n"
NONE = "# there was no file\n"

def as_factory(argv):
    """The questions are asked as the factory's own user: its settings, its Codex login. -> (exit code, output)"""
    p = subprocess.run(["runuser", "-u", FACTORY, "--", "env", f"HOME={os.path.expanduser('~' + FACTORY)}", sys.executable, "-B", str(RUNNER / "role_switch.py"), *argv],
                       stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    return p.returncode, (p.stdout + p.stderr).strip()

def write(path, text):
    """In one step, owned by root, readable by all, writable by root only."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f: f.write(text)
        os.chmod(tmp, 0o644); os.replace(tmp, path)
    except OSError: Path(tmp).unlink(missing_ok=True); raise

def show(rows): return "\n".join(f"  {r:<13}{rows[r]}" for r in S.ROLES)

def main(argv, ask=as_factory, euid=None, path=None):
    """-> 0 done / already so / shown, 1 refused, nothing changed, 2 wrong arguments."""
    ap = argparse.ArgumentParser(prog=Path(__file__).name, allow_abbrev=False, description="which tool runs each step of the factory")
    ap.add_argument("rows", nargs="*", metavar="step=value")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    g.add_argument("--undo", action="store_true", help="put back the values from before the last change")
    try: a = ap.parse_args(argv)
    except SystemExit as e: return e.code
    if S is None: print(f"{RUNNER} is not the runner folder. Nothing changed."); return 1
    want = dict(x.partition("=")[::2] for x in a.rows)
    wrong = [x for x in a.rows if x.partition("=")[0] not in S.ROLES or not S.parse(x.partition("=")[2])]
    if wrong or len(want) != len(a.rows) or a.undo and a.rows:
        print("Not understood: " + (" ".join(wrong) or "one value per step, and --undo alone") + f". Steps: {' '.join(S.ROLES)}. Example: worker=codex. Nothing changed."); return 2
    if (getattr(os, "geteuid", lambda: -1)() if euid is None else euid) != 0:
        print(f"Only the owner can change this: it needs root on the server. On the PC, in PowerShell: {ONE} {' '.join(argv)}".rstrip()); print("Nothing changed."); return 0 if a.check else 1
    path = Path(path or localcfg.OWNER_FILE); bak = path.with_name(path.stem + ".before.toml")
    try: old_text = path.read_text(encoding="utf-8") if path.exists() else ""
    except (OSError, ValueError) as e: print(f"{path} cannot be read ({e}). Nothing changed."); return 1
    if a.undo:
        if not bak.exists(): print("There is no earlier change to undo. Nothing changed."); return 0
        prev = bak.read_text(encoding="utf-8")
        if prev == NONE: path.unlink(missing_ok=True)
        else: write(path, prev)
        bak.unlink(); print("Undone. Now:\n" + show(now(path))); return 0
    rows = now(path)
    if not want: print("Now:\n" + show(rows)); return 0
    new = {**rows, **want}; changed = [r for r in S.ROLES if new[r] != rows[r]]
    if not changed: print("Already so. Nothing changed.\n" + show(rows)); return 0
    bad = False
    for r in changed:
        if new[r] == "claude": continue
        try: rc, out = ask(["missing", r, new[r]])
        except (OSError, subprocess.TimeoutExpired) as e: rc, out = 1, f"the check did not finish ({type(e).__name__})"
        if rc != 0: bad = True; print(f"REFUSED {r}={new[r]}. Missing:\n" + "\n".join(f"  - {l}" for l in (out or "the check gave no answer").splitlines()[-8:]))
    if bad: print("Nothing changed."); return 1
    say = ", ".join(f"{r}: {rows[r]} -> {new[r]}" for r in changed)
    if a.check: print(f"CHECK: all there. Would set {say}. Nothing changed."); return 0
    text = HEAD + "[role_routing]\n" + "".join(f'{r} = "{new[r]}"\n' for r in S.ROLES)
    if tomllib.loads(text)["role_routing"] != new: print("The new file would not read as expected. Nothing changed."); return 1
    write(bak, old_text or NONE); write(path, text)
    print(f"Done: {say}.\nBackup: {bak}. Undo: the same command with --undo in place of the steps.\n" + show(now(path))); return 0

def now(path):
    """The value of every step as the factory reads it: this file, else (before the first change) the older router switch."""
    real, localcfg.OWNER_FILE = localcfg.OWNER_FILE, str(path)
    try: got = localcfg.load(RUNNER).get("role_routing") or {}
    finally: localcfg.OWNER_FILE = real
    return {r: got.get(r, "claude") for r in S.ROLES}

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100, #4113
    except ModuleNotFoundError: pass
    sys.exit(main(sys.argv[1:]))
