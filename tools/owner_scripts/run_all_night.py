#!/usr/bin/env python3
"""Owner script (#2547, #1486, #1673): runs the safe owner scripts in one go. Agents never run it.
Step 1: runs --check on every script of the list and prints a table (script, result); stops if any check fails (nothing changed).
Step 2: asks ONE y/n, then applies them in this order: 2422, 2425, 2055, 1732, 1890, 1837, 2067, 1858. Stops at the first failure and says what was applied.
Left OUT (own steps: secrets, prompts or blocked): 2240, 2415, 2091, 1881, 2456, 2251.
One backup folder for all (outside the repo, path printed): a copy of every file the scripts can touch, plus each script's own backups (OREN_HOME points into it).
One undo command: `--undo <folder>` puts every saved file back (a file that did not exist is deleted) and lists the undo lines of what is not a file (a PR branch, a scheduled task).
  --check  = dry run: only step 1 (the checks), changes NOTHING (no file, no backup, no question).
  any other flag stops with an error and exit code 2 BEFORE any change (strict argparse below).
Run from the repo root: python3 tools/owner_scripts/run_all_night.py [--check]"""
import argparse, json, os, shutil, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431: the python path to print

HERE = Path(__file__).resolve().parent
ORDER = ["2422", "2425", "2055", "1732", "1890", "1837", "2067", "1858"]   # the executor list; OUT: 2240 2415 2091 1881 2456 2251

def find(scripts_dir, num):
    got = sorted(Path(scripts_dir).glob(f"{num}_*.py"))
    return got[0] if got else None

def files_to_save(root, home):
    """Every file the listed scripts can change (repo files and the owner's user files)."""
    root, home = Path(root), Path(home)
    cfg = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude")
    return [root / "CLAUDE.md", root / ".claude/settings.local.json", root / "tools/runner/config.toml", root / "tools/runner/config.local.toml",
            cfg / "settings.json", cfg / "CLAUDE.md"]

def run_script(path, flags, cwd, env=None):
    p = subprocess.run([sys.executable, "-B", str(path), *flags], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=600)
    return p.returncode, (p.stdout or "") + (p.stderr or "")

def snapshot(folder, paths):
    (folder / "files").mkdir(parents=True, exist_ok=True)
    items = []
    for i, p in enumerate(paths):
        ex = p.is_file()
        if ex: shutil.copy2(p, folder / "files" / str(i))
        items.append({"path": str(p), "existed": ex, "copy": str(i)})
    return items

def undo_lines(out):
    return [l.strip() for l in out.splitlines() if "undo" in l.lower()]

def main(check=False, root=None, scripts_dir=None, order=None, home=None, backup_root=None, ask=input, run=run_script):
    """-> 0 done / checks ok (dry run), 1 nothing changed (a reason is printed), 2 stopped half-way (what was applied + the undo are printed)."""
    root = Path(root or Path.cwd()); scripts_dir = Path(scripts_dir or HERE); order = order or ORDER; home = Path(home or Path.home())
    rows, bad = [], False
    for num in order:
        s = find(scripts_dir, num)
        if not s: rows.append((num, "MISSING")); bad = True; continue
        rc, out = run(s, ["--check"], root)
        ok = rc == 0; bad |= not ok
        last = (out.strip().splitlines() or [""])[-1][:90]
        rows.append((s.name, ("ok  " if ok else f"FAIL (exit {rc}) ") + last))
    print("Step 1: checks (nothing is changed)"); w = max(len(r[0]) for r in rows)
    for n, r in rows: print(f"  {n.ljust(w)}  {r}")
    if bad: print("A check failed. Nothing changed."); return 1
    if check: print("All checks ok. Nothing changed."); return 0
    if ask("Step 2: apply all of them in this order: " + ", ".join(order) + ". Apply? [y/N] ").strip().lower() != "y":
        print("Not applied. Nothing changed."); return 1
    root_bak = Path(backup_root or (Path(os.environ.get("OREN_HOME") or home / "factory_backups")))
    folder = root_bak / f"night-{time.strftime('%Y%m%d-%H%M%S')}"
    items = snapshot(folder, files_to_save(root, home)); (folder / "scripts").mkdir(parents=True, exist_ok=True)
    manifest = {"files": items, "applied": []}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"Backup folder (all backups are in it): {folder}")
    undo = _py.cmd(f"tools/owner_scripts/run_all_night.py --undo {folder}")
    env = dict(os.environ, OREN_HOME=str(folder / "scripts"))
    for num in order:
        s = find(scripts_dir, num); rc, out = run(s, [], root, env)
        print(f"--- {s.name} (exit {rc})\n{out.rstrip()}")
        if rc != 0:
            print(f"STOPPED at {s.name}. Applied before it: {', '.join(manifest['applied']) or 'nothing'}. Undo all: {undo}"); return 2
        manifest["applied"].append(s.name); manifest.setdefault("undo", {})[s.name] = undo_lines(out)
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"Done: {len(order)} scripts applied. Undo all: {undo}"); return 0

def undo(folder):
    """-> 0 restored, 1 nothing changed (no manifest)."""
    folder = Path(folder); mf = folder / "manifest.json"
    if not mf.is_file(): print(f"No manifest.json in {folder}. Nothing changed."); return 1
    m = json.loads(mf.read_text(encoding="utf-8"))
    for it in m["files"]:
        p = Path(it["path"])
        if it["existed"]: p.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(folder / "files" / it["copy"], p); print(f"restored {p}")
        elif p.exists(): p.unlink(); print(f"deleted {p} (did not exist before)")
    manual = [(n, l) for n, ls in m.get("undo", {}).items() for l in ls if "restore" not in l.lower() and "copy" not in l.lower()]
    if manual:
        print("Not a file, undo by hand:"); [print(f"  {n}: {l}") for n, l in manual]
    print("Files restored."); return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: only the checks, change nothing")
    ap.add_argument("--undo", metavar="FOLDER", help="put back every file saved in that backup folder")
    return ap.parse_args(argv)

if __name__ == "__main__":
    a = parse(sys.argv[1:]); sys.exit(undo(a.undo) if a.undo else main(check=a.check))
