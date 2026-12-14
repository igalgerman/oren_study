#!/usr/bin/env python3
"""Owner script (#1837, #1486, #1673). Agents never run it. Moves YOUR edits of tools/runner/config.toml (e.g. the credit review switches)
into the untracked tools/runner/config.local.toml, which the runner reads over config.toml. config.toml is then clean again, so the main
checkout fast-forwards by itself (the sync skip alarm names this script).
Rules: backup first (outside the repo, path printed); changes nothing if anything is unexpected (an edit that is not a plain changed value,
an existing config.local.toml); verifies the merged result equals your old config before it says Done; prints the undo.
  --check  = dry run: changes NOTHING (no file, no backup) and prints which values would move.
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
The checkout it fixes is the git repo of the CURRENT folder (not where this file lies), so it also runs as a copy outside the repo,
which is how the to-do item runs it on a checkout that is behind (the file is not there yet, and an untracked copy inside would block the
fast-forward). In the repo folder:
  git fetch origin
  git show origin/main:tools/owner_scripts/1837_config_local.py > ../1837.py
  python3 ../1837.py --check"""
import argparse, json, os, subprocess, sys, time, tomllib
from pathlib import Path

CFG, LOCAL = "tools/runner/config.toml", "tools/runner/config.local.toml"

def diff(head, work):
    """-> (overrides dict, problems list). Only changed plain values (top level or one table deep) count as overrides."""
    over, bad = {}, []
    for k in sorted(set(head) | set(work)):
        h, w = head.get(k), work.get(k)
        if h == w: continue
        if k not in head or k not in work: bad.append(f"key {k!r} added or removed"); continue
        if isinstance(h, dict) and isinstance(w, dict):
            for kk in sorted(set(h) | set(w)):
                if h.get(kk) == w.get(kk): continue
                if kk not in h or kk not in w or isinstance(w[kk], (dict, list)) or isinstance(h[kk], (dict, list)): bad.append(f"{k}.{kk} added, removed or not a plain value")
                else: over.setdefault(k, {})[kk] = w[kk]
        elif isinstance(w, (dict, list)) or isinstance(h, (dict, list)): bad.append(f"{k} is not a plain value")
        else: over[k] = w
    return over, bad

def val(v): return json.dumps(v) if isinstance(v, str) else str(v).lower() if isinstance(v, bool) else repr(v)

def emit(over):
    top = [f"{k} = {val(v)}" for k, v in over.items() if not isinstance(v, dict)]
    tabs = [f"[{k}]\n" + "\n".join(f"{kk} = {val(vv)}" for kk, vv in v.items()) for k, v in over.items() if isinstance(v, dict)]
    return "# Owner overrides over tools/runner/config.toml (#1837). Untracked; written by tools/owner_scripts/1837_config_local.py\n" + "\n\n".join(["\n".join(top)] * bool(top) + tabs) + "\n"

def merged(head, over):   # own copy of localcfg.merge (one table deep is all diff() allows): the script runs as a copy on a checkout that may not have localcfg.py yet
    out = dict(head)
    for k, v in over.items(): out[k] = {**out[k], **v} if isinstance(v, dict) else v
    return out

def checkout(cwd=None):
    """The top folder of the git repo the owner is in ('' = not inside one)."""
    p = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    return p.stdout.strip() if p.returncode == 0 else ""

def main(check=False, root=None, backup_dir=None, cwd=None):
    """-> 0 done / already done / nothing to move, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = root or checkout(cwd)
    if not root: print("This folder is not inside the repo. Open the repo folder and run it there. Nothing changed."); return 1
    root = Path(root); print(f"Checkout: {root}")
    cfg, loc = root / CFG, root / LOCAL
    if not cfg.is_file(): print(f"{CFG} not found here: this is not the repo folder. Nothing changed."); return 1
    p = subprocess.run(["git", "-C", str(root), "show", f"HEAD:{CFG}"], capture_output=True)
    if p.returncode: print("Cannot read the committed config.toml (git show failed). Nothing changed."); return 1
    head_b, work_b = p.stdout, cfg.read_bytes()
    try: head, work = tomllib.loads(head_b.decode("utf-8")), tomllib.loads(work_b.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e: print(f"config.toml does not parse ({e}). Nothing changed."); return 1
    if head_b == work_b:
        print("Already done. config.toml has no local edits." + (f" {LOCAL} exists." if loc.exists() else "") + " Nothing changed."); return 0
    over, bad = diff(head, work)
    if bad: print("Unexpected edits in config.toml: " + "; ".join(bad) + ". Nothing changed."); return 1
    if not over: print("config.toml differs from the committed one only in comments or layout. Nothing changed."); return 1
    if loc.exists(): print(f"{LOCAL} already exists; will not overwrite it. Nothing changed."); return 1
    for k, v in over.items(): print(f"  moves: {k} = {v}")
    if check: print(f"CHECK: would back up config.toml, write {LOCAL} with these values and restore config.toml to the committed version. Nothing changed."); return 0
    bak = Path(backup_dir or Path(os.environ.get("OREN_HOME") or Path.home() / ".oren") / "backups" / f"1837-{time.strftime('%Y%m%d-%H%M%S')}")
    bak.mkdir(parents=True, exist_ok=True); (bak / "config.toml").write_bytes(work_b); print(f"Backup: {bak / 'config.toml'}")
    undo = f"copy {bak / 'config.toml'} over {cfg} and delete {loc}"
    try:
        loc.write_text(emit(over), encoding="utf-8", newline="\n")
        cfg.write_bytes(head_b)
        if merged(head, tomllib.loads(loc.read_text(encoding="utf-8"))) != work: raise ValueError("the merged result differs from your old config")
    except (OSError, ValueError) as e:
        try: cfg.write_bytes(work_b); loc.unlink(missing_ok=True)
        except OSError: print(f"Stopped half-way ({e}). Undo: {undo}"); return 2
        print(f"Stopped ({e}); your config.toml is restored. Nothing changed."); return 1
    print(f"Done. config.toml is clean; your values are in {LOCAL}. Undo: {undo}")
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__, cwd_repo=True)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
