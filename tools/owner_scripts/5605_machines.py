#!/usr/bin/env python3
"""#5605: write the machine settings of a server move on both sides: [machines.<name>] and this_machine in each tools/runner/config.local.toml.
Run on the PC, in the factory's checkout, after tools/setup/setup.sh ran on the server:
    python3 tools/owner_scripts/5605_machines.py [--check] [--host factory] [--checkout factory/a] [--name server]
--host = the ssh name of the server (key login as its factory user). --checkout = its checkout, as seen from that user's home.
Each file is backed up first (owner_backups/ in that machine's private folder; the undo command is printed). --check changes nothing. If either side looks wrong
(a file that does not read, another value already there, no answer), nothing is written on either. It writes no key and no login. Agents do not run it.
Test: tools/test_machines_5605.py"""
import argparse, json, os, re, subprocess, sys, time, tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); import _py   # #2431: the python path to print

LOCAL = "tools/runner/config.local.toml"

class Wrong(Exception): pass

def plan(path, me, name, table, must_exist=False):
    """Reads only. -> (old text or None, new text). table = the keys [machines.<name>] needs; an existing `sessions` list is the owner's."""
    try: old = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        if must_exist: raise Wrong(f"no {path}: run `bash tools/setup/setup.sh` there first")
        old = None
    text = old or "# This machine's own values over tools/runner/config.toml (never committed)\n"
    try: d = tomllib.loads(text)
    except ValueError as e: raise Wrong(f"{path} does not read ({e})")
    if d.get("this_machine", me) != me: raise Wrong(f"{path} already says this_machine = {d['this_machine']!r}, not {me!r}")
    all_ = d.get("machines", {}); cur = all_.get(name) if isinstance(all_, dict) else None
    if not isinstance(all_, dict) or not isinstance(cur, (dict, type(None))): raise Wrong(f"{path}: [machines] is not a table")
    add = {}
    for k, v in table.items():
        if cur is None or k not in cur: add[k] = v
        elif k != "sessions" and cur[k] != v: raise Wrong(f"{path}: [machines.{name}] already has another `{k}`")
    new = text if text.endswith("\n") else text + "\n"
    if add:
        lines = "".join(f"{k} = {json.dumps(v)}\n" for k, v in add.items())
        head = re.search(rf"(?m)^[ \t]*\[machines\.{re.escape(name)}\][^\n]*\n", new)
        if head: new = new[:head.end()] + lines + new[head.end():]
        elif cur is None: new += f"[machines.{name}]\n{lines}"
        else: raise Wrong(f"{path}: [machines.{name}] is written in a form this script does not edit")
    if "this_machine" not in d: new = f"this_machine = {json.dumps(me)}\n" + new      # at the top: above every table
    if new == text and old is not None: return old, old
    want = {**d, "this_machine": me, "machines": {**all_, name: {**(cur or {}), **add}}}
    try: got = tomllib.loads(new)
    except ValueError: got = None
    if got != want and not (not add and "machines" not in d and got == {**d, "this_machine": me}): raise Wrong(f"{path} cannot be edited safely")
    return old, new

def write(path, old, new, backups):
    """Backup first, then the new text -> the lines to print."""
    said = []
    if old is not None:
        kept = backups / f"5605-{time.strftime('%Y%m%d-%H%M%S')}-config.local.toml"
        kept.parent.mkdir(parents=True, exist_ok=True); kept.write_text(old, encoding="utf-8", newline="")
        said += [f"Backup: {kept}", "Undo: " + _py.cmd(f'-c "import shutil,sys; shutil.copyfile(sys.argv[1], sys.argv[2])" "{kept}" "{path}"')]
    else: said.append("Undo: " + _py.cmd(f'-c "import os,sys; os.remove(sys.argv[1])" "{path}"'))
    path.parent.mkdir(parents=True, exist_ok=True); tmp = path.with_suffix(".tmp")
    tmp.write_text(new, encoding="utf-8", newline=""); os.replace(tmp, path)
    return said + [f"CHANGED wrote {path}"]

def private_backups():
    sys.path.insert(0, str(HERE.parent / "runner"))
    import scrub
    return scrub.HOME / "owner_backups"

def receive(name, check, root, backups):
    """The server's side: one JSON line back."""
    try:
        path = root / LOCAL; old, new = plan(path, name, name, {"sessions": []}, must_exist=True)
        if old == new: ok, lines, changed = True, [], False
        elif check: ok, lines, changed = True, [f"WOULD write {path}"], True
        else: ok, lines, changed = True, write(path, old, new, backups), True
    except (Wrong, OSError) as e: ok, lines, changed = False, [str(e)], False
    print(json.dumps({"ok": ok, "lines": lines, "changed": changed})); return 0 if ok else 1

def _run(argv):
    try: p = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired): return 127, ""
    return p.returncode, p.stdout

def parser():
    ap = argparse.ArgumentParser(prog="5605_machines.py", allow_abbrev=False, description="write the machine settings on both sides")
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    ap.add_argument("--host", default="factory", help="the ssh name of the server (default: factory)")
    ap.add_argument("--checkout", default="factory/a", help="its checkout, from the home of the ssh user (default: factory/a)")
    ap.add_argument("--name", default="server", help="the server's name in [machines] (default: server)")
    ap.add_argument("--receive", action="store_true", help="the server's side (used by this script itself)")
    return ap

def main(argv, root=ROOT, run=_run, backups=None):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 wrong flag or stopped half-way."""
    try: a = parser().parse_args(argv)
    except SystemExit as e: return e.code
    backups = backups or private_backups()
    if a.name == "pc" or not re.fullmatch(r"[a-z][a-z0-9_-]*", a.name) or not re.fullmatch(r"\w[\w.@-]*", a.host) or not re.fullmatch(r"[\w/][\w./-]*", a.checkout):
        print("--name, --host or --checkout is not a plain name. Nothing changed."); return 1
    if a.receive: return receive(a.name, a.check, Path(root), backups)
    ssh = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", a.host]
    again = lambda *more: _py.cmd(" ".join([f"tools/owner_scripts/{Path(__file__).name}", *argv, *more]))
    remote = lambda f: [*ssh, "python3", f"{a.checkout}/tools/{f}"]
    path = Path(root) / LOCAL
    try: old, new = plan(path, "pc", a.name, {"switch": [*remote("move/switch.py"), "serve"], "open": [*remote("runner/link.py"), "serve"], "herdr": a.host})
    except (Wrong, OSError) as e: print(f"{e}. Nothing changed."); return 1

    if old is None and (Path(root) / ".git").is_file():      # (#5260) a worktree: its new file would leave the main checkout unset
        print(f"{root} is a git worktree with no {LOCAL}: run it from the main checkout: {again()} . Nothing changed."); return 1

    def server(*flags):
        _, out = run([*remote(f"owner_scripts/{Path(__file__).name}"), "--receive", "--name", a.name, "--checkout", a.checkout, *flags])
        try: got = json.loads(out.strip().splitlines()[-1]); return got["ok"], got["lines"], got["changed"]
        except (IndexError, ValueError, KeyError, TypeError): return None

    got = server("--check")      # both sides are read before either is written
    if got is None: print(f"{a.name} did not answer over `ssh {a.host}` (is its checkout up to date?). Nothing changed."); return 1
    ok, lines, there = got
    if not ok: print(f"{a.name}: {'; '.join(lines)}. Nothing changed."); return 1
    if old == new and not there: print("nothing to change"); return 0
    if a.check:
        for line in lines: print(f"{a.name}: {line}")
        if old != new: print(f"WOULD write {path}")
        return 0
    if there:
        got = server()
        if got is None: print(f"{a.name} did not answer while writing: the PC is not changed. Look at its config.local.toml, then run: {again('--check')}"); return 2
        for line in got[1]: print(f"{a.name}: {line}")
        if not got[0]: return 1
    if old != new:
        try:
            for line in write(path, old, new, backups): print(line)
        except OSError as e: print(f"Stopped half-way: {a.name} is written, the PC is not ({e}). Run again: {again()}"); return 2
    return 0

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass
    if not parser().parse_args(sys.argv[1:]).check and (os.environ.get("CLAUDECODE") or os.environ.get("OREN_ROLE")):
        print("This writes the factory's machine settings: the owner runs it in a terminal, agents do not. Nothing changed."); sys.exit(1)
    sys.exit(main(sys.argv[1:]))
