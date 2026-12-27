#!/usr/bin/env python3
"""Owner script (#3381): delete the two unused cloud-trigger repo secrets (CLAUDE_TRIGGER_URL, CLAUDE_TRIGGER_TOKEN). Deleting cannot be undone, so agents never run it (only --check).
  --check  = dry run: lists the two secret NAMES and whether they exist; changes NOTHING. Refuses (exit 1) while cloud-trigger.yml is still on main or a file still names them.
  no flags = asks you to type `yes`, then deletes only those two. GitHub never returns a secret value: there is NO backup; undo = `gh secret set <NAME>` with a value from your own store.
  any other flag stops with exit code 2 BEFORE any change. Needs the gh CLI logged in with access to the repo.
Run from any folder: python3 <repo>/tools/owner_scripts/3381_delete_trigger_secrets.py [--check]"""
import argparse, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import _py   # #2431
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
try: import utf8run as U
except ModuleNotFoundError:   # a lone copy of the script (no tools/ next to it)
    class U:
        run = staticmethod(lambda cmd, **kw: subprocess.run(cmd, text=True, encoding="utf-8", errors="replace", **kw))
NAMES = ("CLAUDE_TRIGGER_URL", "CLAUDE_TRIGGER_TOKEN")
WORKFLOW = ".github/workflows/cloud-trigger.yml"
SELF = {"tools/runner/owner_todo_seed.json", "tools/owner_scripts/3381_delete_trigger_secrets.py", "tools/test_owner_script_3381.py", "tools/owner_scripts/registry/3381.json"}

def _repo():
    try:
        sys.path.insert(0, str(ROOT / "tools")); import projects; return projects.repo_for("game")
    except Exception: return None   # no registry: gh uses the repo of the current folder

def _gh(*args):
    repo = _repo()
    try: r = U.run(["gh", *args, *(["--repo", repo] if repo else [])], capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e: return 1, str(e)
    return r.returncode, r.stdout + r.stderr

def _workflow_on_main():
    if (ROOT / WORKFLOW).exists(): return True
    try: return subprocess.run(["git", "cat-file", "-e", "origin/main:" + WORKFLOW], cwd=ROOT, capture_output=True).returncode == 0
    except OSError: return False

def _files_naming():
    try: ls = U.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=ROOT, capture_output=True).stdout.split("\n")
    except OSError: return []
    hit = []
    for f in ls:
        p = ROOT / f
        if not f or f in SELF or not p.is_file() or p.stat().st_size > 2_000_000: continue
        try: t = p.read_text(encoding="utf-8", errors="ignore")
        except OSError: continue
        if any(n in t for n in NAMES): hit.append(f)
    return hit

def main(check=False, gh=_gh, ask=input, workflow_on_main=_workflow_on_main, files_naming=_files_naming):
    """-> 0 done / already done, 1 nothing changed (a reason is printed)."""
    if workflow_on_main(): print(WORKFLOW + " is still on main. Nothing changed."); return 1
    named = files_naming()
    if named: print("Files still name the secrets: " + ", ".join(named[:10]) + ". Nothing changed."); return 1
    rc, out = gh("secret", "list")
    if rc != 0: print("Cannot read the repo secrets (gh logged in? access?): " + out.strip()[:200] + " Nothing changed."); return 1
    have = {l.split()[0] for l in out.splitlines() if l.strip()}
    todo = [n for n in NAMES if n in have]
    for n in NAMES: print("%s: %s" % (n, "exists" if n in have else "not set"))
    if check: print("CHECK: would delete %s after you type yes. Nothing changed." % (", ".join(todo) or "nothing")); return 0
    if not todo: print("Already done: neither secret exists."); return 0
    print("There is NO backup: GitHub never returns a secret value. Deleting cannot be undone.")
    if ask("Type yes to delete %s: " % ", ".join(todo)).strip() != "yes": print("Not confirmed. Nothing changed."); return 1
    for n in todo:
        rc, o = gh("secret", "delete", n)
        if rc != 0: print("Could not delete %s: %s\nStopped; check `gh secret list`." % (n, o.strip()[:200])); return 2
        print("Deleted " + n)
    for n in todo: print("Undo: gh secret set " + n + "   (value from your own store)")
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)
    except ModuleNotFoundError: pass
    sys.exit(main(check=parse(sys.argv[1:]).check))
