#!/usr/bin/env python3
"""#1637 (move end T5, plan docs/plan-three-repos.md 4b step 5): OWNER script, agents never run it (#1486). Freezes the OLD repo, then makes it private (and freezes it again).
  python3 tools/split/owner_archive_old_repo.py --old OWNER/OLD --new OWNER/NEW [--check]   step 1: FREEZE (Actions off, old deploy secrets deleted, then archive)
  python3 tools/split/owner_archive_old_repo.py --old OWNER/OLD --new OWNER/NEW --private [--check]   step 2: un-archive, private, archive again (only on a frozen repo)
  python3 tools/split/owner_archive_old_repo.py --old OWNER/OLD --verify                              the done check: prints OK only when private + archived + no workflow can run
Refuses (exit 2, changes nothing) when: the new repo has not been green for one full day (the 24 h clock of cutover_watch.py is not `done`), config.toml
does not point at the new repo yet, gh is another account, a workflow run is queued or running in the old repo, or (step 2) the old repo is not frozen yet.
Never private before the freeze: a private Free repo has no branch rule and metered CI. GitHub refuses a visibility change on an ARCHIVED repo, so step 2 runs: un-archive, set private, archive again; Actions stay off all the time, so no workflow can start in between (--verify checks it). --check prints the plan, the secrets it would delete (names only) and the undo, and changes NOTHING (#3366: --dry-run is gone).
The settings JSON of the old repo is saved to a backup file before any change. Unknown flag = exit 2. Step 1 also deletes the deploy secrets this repo's frozen workflows no longer need (SECRETS_TO_DROP; only the ones that exist); a backup note with their NAMES and the date (never values) is written first; the undo is to set them again (owner script 796a for CLOUDFLARE_API_TOKEN). The interaction limit stays as it is.
WAY BACK (unarchive + public again; owner click or these commands): gh api -X PATCH repos/OLD -F archived=false ; gh api -X PATCH repos/OLD -f visibility=public -F private=false ;
gh api -X PUT repos/OLD/actions/permissions -F enabled=true . Then it is whole again (work done in the new repo meanwhile is re-filed back, plan 4b).
Not done here: deleting the old repo or purging caches."""
import argparse, json, sys, time
from pathlib import Path
import os as _o; sys.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); import utf8run   # #1111: one UTF-8 helper
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))

DAY = 24 * 3600
SECRETS_TO_DROP = ("CLOUDFLARE_API_TOKEN", "KID_NAME")   # the deploy secrets: the game deploys from its own repo now, a frozen archive needs none
BACKUP_DIR = Path("~/.oren/backups").expanduser()    # the private folder outside the repo

def _read(path):
    r = utf8run.run(["gh", "api", path], capture_output=True)
    return r.returncode, (r.stdout or r.stderr)
def _exec(cmd, body=None):
    r = utf8run.run(cmd, capture_output=True, input=body)
    return r.returncode, (r.stdout or r.stderr)
def _watch():
    import cutover_watch; return cutover_watch.load()
def _infra():
    import repos; return repos.INFRA
READ, EXEC, WATCH, INFRA, NOW = _read, _exec, _watch, _infra, time.time    # tests swap in fakes

def rj(path):
    rc, out = READ(path)
    try: return rc, json.loads(out or "null")
    except ValueError: return rc, None

def state(old):
    """-> (repo json or None, actions enabled or None, runs queued/running or None). Read-only."""
    rc, r = rj(f"repos/{old}")
    rc2, a = rj(f"repos/{old}/actions/permissions")
    runs = 0
    for s in ("in_progress", "queued"):
        rc3, x = rj(f"repos/{old}/actions/runs?status={s}")
        if rc3 or not isinstance(x, dict): runs = None; break
        runs += int(x.get("total_count") or 0)
    return (r if not rc and isinstance(r, dict) else None), (a.get("enabled") if not rc2 and isinstance(a, dict) else None), runs

def frozen(repo, actions): return bool(repo) and repo.get("archived") is True and actions is False

def watch_ok(w, now):
    """The new repo has been green for one full day: the clock ran at least 24 h and is `done`, and `done` is not in the future."""
    return bool(w.get("start") and w.get("done") and w["done"] - w["start"] >= DAY - 120 and w["done"] <= now + 60)

def refusal(old, new, private_step, now):
    w = WATCH()
    if not watch_ok(w if isinstance(w, dict) else {}, now): return f"the new repo has not been green for one full day (the 24 h watch of cutover_watch.py is not done)"
    if INFRA() != new: return f"config.toml `repo` is not {new} yet: the switch (T4) comes first"
    rc, me = rj("user")
    if not isinstance(me, dict) or not me.get("login"): return "cannot read who gh is logged in as (gh auth status)"
    if me["login"].lower() != old.split("/")[0].lower(): return f"gh is logged in as another account than {old.split('/')[0]}"
    repo, actions, runs = state(old)
    if repo is None: return f"cannot read {old}"
    if runs is None: return "cannot read the workflow runs of the old repo"
    if runs: return f"{runs} workflow run(s) still queued or running in {old}: wait until they end"
    if private_step and not frozen(repo, actions): return f"{old} is not frozen yet (Actions off + archived): run step 1 first"
    return ""

def drop_names(old):
    """-> the names of SECRETS_TO_DROP that exist in the old repo (names only, never values); None when the list cannot be read."""
    rc, x = rj(f"repos/{old}/actions/secrets?per_page=100")
    if rc or not isinstance(x, dict): return None
    have = {str(i.get("name")) for i in x.get("secrets") or []}
    return [n for n in SECRETS_TO_DROP if n in have]

def commands(old, private_step, drop=()):
    a = lambda *x: ["gh", "api", *x]
    if private_step: return [a("-X", "PATCH", f"repos/{old}", "-F", "archived=false"), a("-X", "PATCH", f"repos/{old}", "-f", "visibility=private", "-F", "private=true"),
                             a("-X", "PATCH", f"repos/{old}", "-F", "archived=true")]
    return ([a("-X", "PUT", f"repos/{old}/actions/permissions", "-F", "enabled=false")] + [a("-X", "DELETE", f"repos/{old}/actions/secrets/{n}") for n in drop]
            + [a("-X", "PATCH", f"repos/{old}", "-F", "archived=true")])

def undo(old, private_step, drop=()):
    if private_step: return f"UNDO: gh api -X PATCH repos/{old} -F archived=false ; gh api -X PATCH repos/{old} -f visibility=public -F private=false   (the repo may be left un-archived with Actions still off: that is safe; archive again with -F archived=true)"
    u = f"UNDO: gh api -X PATCH repos/{old} -F archived=false ; gh api -X PUT repos/{old}/actions/permissions -F enabled=true   (un-archive, Actions on again)"
    if drop: u += f"\nUNDO secrets: set {', '.join(drop)} again in {old} (owner script 796a for CLOUDFLARE_API_TOKEN: python3 tools/owner_scripts/796_cf_token.py); the values are not saved anywhere"
    return u

def backup(old, step, now, drop=()):
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    rc, r = rj(f"repos/{old}"); rc2, a = rj(f"repos/{old}/actions/permissions")
    p = BACKUP_DIR / f"archive-old-{old.replace('/', '.')}-{step}-{time.strftime('%Y%m%d-%H%M%S', time.localtime(now))}.json"
    p.write_text(json.dumps({"repo": old, "step": step, "found": r if not rc else "unreadable", "actions": a if not rc2 else "unreadable",
                              "secrets_deleted": list(drop), "date": time.strftime("%Y-%m-%d", time.localtime(now))}, indent=1), encoding="utf-8")
    return p

def verify(old, out):
    """The T1 done check for the old repo: private + archived + no workflow can run (Actions off, nothing queued or running)."""
    repo, actions, runs = state(old)
    if repo is None: out(f"NOT OK: cannot read {old}"); return 1
    bad = [w for w, ok in (("private", repo.get("private") is True), ("archived", repo.get("archived") is True), ("Actions off", actions is False),
                           ("no workflow runs", runs == 0)) if not ok]
    if bad: out("NOT OK: " + ", ".join(bad)); return 1
    out(f"{old}: private, archived, Actions off, no runs\nOK"); return 0

def main(argv=None, out=print):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], allow_abbrev=False)
    ap.add_argument("--old", required=True, help="OWNER/NAME of the old repo"); ap.add_argument("--new", help="OWNER/NAME of the fresh repo (config.toml must point at it)")
    ap.add_argument("--private", action="store_true", help="step 2: make the frozen old repo private")
    ap.add_argument("--verify", action="store_true", help="the done check: private + archived + no workflow can run")
    ap.add_argument("--check", dest="dry", action="store_true", help="dry run: print the plan, change nothing")
    a = ap.parse_args(argv)
    if a.verify: return verify(a.old, out)
    if not a.new: out("--new is required"); return 2
    now = NOW()
    why = refusal(a.old, a.new, a.private, now)
    if why: out(f"REFUSED: {why}. Nothing changed."); return 2
    drop = [] if a.private else drop_names(a.old)
    if drop is None: out("REFUSED: cannot read the Actions secrets of the old repo. Nothing changed."); return 2
    cmds = commands(a.old, a.private, drop)
    out(f"{'DRY RUN: would run' if a.dry else 'Running'} ({'step 2: private' if a.private else 'step 1: freeze'}) for {a.old}:")
    for c in cmds: out("  " + " ".join(c))
    out(undo(a.old, a.private, drop))
    if not a.private: out("secrets it would delete (names only): " + (", ".join(drop) or "none") if a.dry else "secrets to delete (names only): " + (", ".join(drop) or "none"))
    if a.dry: out("dry run: nothing was changed"); return 0
    out(f"backup of the found state: {backup(a.old, 'private' if a.private else 'freeze', now, drop)}")
    for c in cmds:
        rc, o = EXEC(c)
        if rc:
            out(f"FAILED rc {rc}: {' '.join(c[:5])} (stopped; the undo line above puts it back)")
            if a.private and c is not cmds[0]:     # un-archived but not private: freeze it again so it is never left open
                rc2, _ = EXEC(cmds[-1]); out("archived again" if not rc2 else f"WARNING: could not archive {a.old} again: run gh api -X PATCH repos/{a.old} -F archived=true")
            return 2
    out("done. " + ("Check it: python3 tools/split/owner_archive_old_repo.py --old " + a.old + " --verify (must end with OK)" if a.private else
                    "Wait for the next day's check, then run step 2 with --private."))
    return 0

if __name__ == "__main__": sys.exit(main())
