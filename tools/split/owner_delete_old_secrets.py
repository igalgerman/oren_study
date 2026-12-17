#!/usr/bin/env python3
"""#3684 (after #3366): deletes the two old deploy secrets (CLOUDFLARE_API_TOKEN, KID_NAME) from the OLD repo, and ONLY that. Making the old repo private stays in owner_archive_old_repo.py (owner-only).
  python3 tools/split/owner_delete_old_secrets.py --old OWNER/OLD [--check]
First an automatic check reads, BY NAME ONLY (never a value), that EVERY repo that deploys now holds both secrets. The deploying repos come from projects.toml (every project with a `deploy`), never from the caller; the old repo among them = refused. A repo missing one, an unreadable or partial list, an API error:
it says which, exits 2 and makes NO delete call. --check prints the same verdict and the plan, and changes nothing. Unknown flag = exit 2.
Registry (id 3684-delete): owner-only. Its CLAUDE.md text (tools/owner_scripts/3684_claude_md_secret_delete.py) is only the first part: script_gate has no class for it yet (follow-up issue), so agents still cannot run it.
An archived repo cannot change secrets: it is un-archived, the two secrets are deleted, it is archived again (Actions stay off all the time). Deleting is irreversible: the undo is to set the secrets again in the old repo (values come from the owner; the backup holds the NAMES only).
Not done here: deleting the old repo, making it private."""
import argparse, json, sys, time
from pathlib import Path
import os as _o; sys.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); import utf8run   # #1111: one UTF-8 helper
import projects

NAMES = ("CLOUDFLARE_API_TOKEN", "KID_NAME")
BACKUP_DIR = Path("~/.oren/backups").expanduser()    # the private folder outside the repo

def _read(path):
    r = utf8run.run(["gh", "api", path], capture_output=True)
    return r.returncode, (r.stdout or r.stderr)
def _exec(cmd, body=None):
    r = utf8run.run(cmd, capture_output=True, input=body)
    return r.returncode, (r.stdout or r.stderr)
READ, EXEC, NOW = _read, _exec, time.time    # tests swap in fakes

def secret_names(repo):
    """-> (set of secret NAMES, '') or (None, why). Names only; a failed call, a wrong shape or a partial page is a failure."""
    rc, out = READ(f"repos/{repo}/actions/secrets?per_page=100")
    if rc: return None, f"cannot read the secrets of {repo} (API error)"
    try: d = json.loads(out or "null")
    except ValueError: d = None
    if not isinstance(d, dict) or not isinstance(d.get("secrets"), list): return None, f"unreadable answer for the secrets of {repo}"
    try: names = {s["name"] for s in d["secrets"]}
    except (TypeError, KeyError): return None, f"unreadable answer for the secrets of {repo}"
    tc = d.get("total_count")
    if not isinstance(tc, int) or isinstance(tc, bool): return None, f"unreadable answer for the secrets of {repo} (no total_count)"
    if tc > len(d["secrets"]): return None, f"partial answer for the secrets of {repo}: {len(d['secrets'])} of {tc}"
    return names, ""

def deploying():
    """The repos that deploy now, from projects.toml (every project with a non-empty `deploy`); tests swap this."""
    return sorted({p["repo"] for p in projects.projects().values() if p.get("deploy")})
DEPLOY = deploying

def refusal(old, deploy):
    """'' when every deploying repo holds both secrets; else why (the first problem)."""
    if not deploy: return "projects.toml names no deploying repo"
    if old in deploy: return f"{old} still deploys (projects.toml): move the deploy to the new repo first"
    for r in deploy:
        names, why = secret_names(r)
        if names is None: return why
        gone = [n for n in NAMES if n not in names]
        if gone: return f"{r} does not hold {' and '.join(gone)}"
    rc, out = READ("user")
    try: login = json.loads(out)["login"]
    except (ValueError, KeyError, TypeError): return "cannot read who gh is logged in as (gh auth status)"
    if rc or login.lower() != old.split("/")[0].lower(): return f"gh is logged in as another account than {old.split('/')[0]}"
    return ""

def main(argv=None, out=print):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], allow_abbrev=False)
    ap.add_argument("--old", required=True, help="OWNER/NAME of the old repo")
    ap.add_argument("--check", dest="dry", action="store_true", help="dry run: print the verdict and plan, change nothing")
    a = ap.parse_args(argv)
    deploy = DEPLOY()
    why = refusal(a.old, deploy)
    if why: out(f"REFUSED: {why}. Nothing deleted."); return 2
    out(f"check OK: {', '.join(deploy)} hold {' and '.join(NAMES)}")
    names, why = secret_names(a.old)
    if names is None: out(f"REFUSED: {why}. Nothing deleted."); return 2
    todo = [n for n in NAMES if n in names]
    if not todo: out(f"{a.old} holds neither secret: nothing to delete."); return 0
    rc, o = READ(f"repos/{a.old}")
    try: archived = json.loads(o).get("archived") is True
    except (ValueError, AttributeError): archived = None
    if rc or archived is None: out(f"REFUSED: cannot read {a.old}. Nothing deleted."); return 2
    g = lambda *x: ["gh", "api", *x]
    cmds = [g("-X", "DELETE", f"repos/{a.old}/actions/secrets/{n}") for n in todo]
    if archived: cmds = [g("-X", "PATCH", f"repos/{a.old}", "-F", "archived=false")] + cmds + [g("-X", "PATCH", f"repos/{a.old}", "-F", "archived=true")]
    out(f"{'DRY RUN: would run' if a.dry else 'Running'} for {a.old}:")
    for c in cmds: out("  " + " ".join(c))
    out(f"UNDO: none for the values (irreversible); set {' and '.join(todo)} again in {a.old} (Settings > Secrets) if ever needed. The backup keeps the names only.")
    if a.dry: out("dry run: nothing was changed"); return 0
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    p = BACKUP_DIR / f"delete-secrets-{a.old.replace('/', '.')}-{time.strftime('%Y%m%d-%H%M%S', time.localtime(NOW()))}.json"
    p.write_text(json.dumps({"repo": a.old, "secret_names_deleted": todo, "archived_before": archived}, indent=1), encoding="utf-8"); out(f"backup (names only): {p}")
    for c in cmds:
        rc, o = EXEC(c)
        if rc:
            out(f"FAILED rc {rc}: {' '.join(c[:5])} (stopped)")
            if archived and c is not cmds[-1]:
                rc2, _ = EXEC(cmds[-1]); out("archived again" if not rc2 else f"WARNING: could not archive {a.old} again: gh api -X PATCH repos/{a.old} -F archived=true")
            return 2
    out("done. Verify: the old repo's secret list no longer names them."); return 0

if __name__ == "__main__":
    try: sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "owner_scripts")); import _start; _start.begin(__file__)   # #4100/#4113: repo root from this file; a held script refuses
    except ModuleNotFoundError: pass
    sys.exit(main())
