#!/usr/bin/env python3
"""#862 owner script (run by the owner, never by agents): sets the two repo secrets the merge workflow needs, from the App settings already in
tools/runner/config.toml: MERGE_APP_ID (github_app_id) and MERGE_APP_KEY (the PEM file named in github_app_key). The values are never printed.
Changes NOTHING when: a secret is already there, config.toml has no App id / key, the key file is missing or is not a PEM private key, or `gh` is not logged in.
Order: MERGE_APP_ID first, MERGE_APP_KEY last, so a present MERGE_APP_KEY means both are set (the owner to-do check reads MERGE_APP_KEY).
Backup: a secret cannot be read back, so there is nothing to back up; the key file itself is only read, never moved or copied.
Undo: gh secret delete MERGE_APP_ID --repo <repo>; gh secret delete MERGE_APP_KEY --repo <repo>.
The script does NOT switch the merge: after it, set merge_where = "actions" in tools/runner/config.toml (the orchestrator does that after a trial).
Run from the repo root: python3 tools/owner_scripts/862_merge_secrets.py   (add --check to only print what it would do; any other flag stops with exit 2)
Owner to-do item: merge-app-secrets (done when MERGE_APP_KEY exists)."""
import argparse, json, subprocess, sys, tomllib
from pathlib import Path

CONFIG = Path("tools/runner/config.toml")

def gh(*a, stdin=None):
    p = subprocess.run(["gh", *a], input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")

def main(check=False, root=None, run=gh):
    """-> 0 done / already done, 1 nothing changed (a reason is printed), 2 stopped half-way (what to undo is printed)."""
    root = Path(root or ".")
    try: cfg = tomllib.loads((root / CONFIG).read_text(encoding="utf-8"))
    except (OSError, ValueError): print(f"Nothing changed: cannot read {CONFIG} (run from the repo root)."); return 1
    repo, app_id, key = cfg.get("repo"), cfg.get("github_app_id"), cfg.get("github_app_key")
    if not (repo and app_id and key): print("Nothing changed: config.toml has no repo / github_app_id / github_app_key."); return 1
    kp = Path(str(key)).expanduser()
    try: pem = kp.read_text(encoding="utf-8")
    except OSError: print(f"Nothing changed: the key file {kp} cannot be read."); return 1
    if "PRIVATE KEY" not in (pem.strip().splitlines() or [""])[0]: print(f"Nothing changed: {kp} is not a PEM private key."); return 1
    rc, out = run("api", f"repos/{repo}/actions/secrets?per_page=100")
    try: have = {s["name"] for s in json.loads(out).get("secrets", [])} if rc == 0 else None
    except (ValueError, KeyError, AttributeError): have = None
    if have is None: print("Nothing changed: cannot read the repo secrets (is gh logged in?)."); return 1
    todo = [n for n in ("MERGE_APP_ID", "MERGE_APP_KEY") if n not in have]
    if not todo: print("Already done: both secrets exist."); return 0
    if check:
        print(f"CHECK: would set {', '.join(todo)} on {repo} (from config.toml and {kp.name}). Nothing changed."); return 0
    for n in todo:
        rc, out = run("secret", "set", n, "--repo", repo, stdin=str(app_id) if n == "MERGE_APP_ID" else pem)
        if rc: print(f"Stopped at {n}: gh said exit {rc}. Undo what was set: gh secret delete <name> --repo {repo}"); return 2
        print(f"Set {n}.")
    print(f"Done. Undo: gh secret delete MERGE_APP_ID --repo {repo}; gh secret delete MERGE_APP_KEY --repo {repo}")
    return 0

def parse(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print what would be done")
    return ap.parse_args(argv)

if __name__ == "__main__":
    try: import _start; _start.begin(__file__)   # #4100: repo root from this file, not the current folder; #4113: a held script refuses
    except ModuleNotFoundError: pass   # a lone copy of the script (no _start.py next to it) runs as before
    sys.exit(main(check=parse(sys.argv[1:]).check))
