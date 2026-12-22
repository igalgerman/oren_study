#!/usr/bin/env python3
"""#1635 (move end T3, plan docs/plan-three-repos.md 4b): OWNER script (#1486): agents run it only via tools/runner/script_gate.py after an independent Opus approver (#4666, owner order in PR 4661)
approves (#2422); a script the gate refuses stays an owner to-do card. Creates the fresh public INFRA repo
and applies its settings. Two phases, because the branch rule needs `main` to exist:
  python tools/split/owner_create_repo.py --repo OWNER/NAME [--check]                   phase 1: create (public, empty) + labels + settings
  python tools/split/owner_create_repo.py --repo OWNER/NAME --settings-only [--check]    phase 2, AFTER the first import: branch rule, then auto-merge
Safe by design: --check (dry run, #3366) prints the plan and changes nothing; any unknown flag stops with exit 2 before any change; the state it found is saved to a backup file first; it REFUSES ("Nothing changed")
when the state is not the expected one (phase 1: the repo already exists, or gh is another account; phase 2: no `main` yet, not public);
it prints how to undo. At the end it runs the T1 check (game_settings.py --check-infra): the owner to-do item is done when that says OK."""
import argparse, json, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_settings as GS
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); import utf8run   # #1111: one UTF-8 helper

def gh_api(path):
    r = utf8run.run(["gh", "api", path], capture_output=True)
    return r.returncode, (r.stdout or r.stderr)
def run_cmd(cmd, body=None):
    r = utf8run.run(cmd, capture_output=True, input=body)
    return r.returncode, (r.stdout or r.stderr)
READ, EXEC = gh_api, run_cmd        # tests swap in fakes
BACKUP_DIR = Path.home() / ".oren" / "backups"
LABEL_COLOR = "ededed"

def read_json(path):
    rc, out = READ(path)
    try: return rc, json.loads(out or "null")
    except ValueError: return rc, None

def commands(repo, phase):
    """phase 'create' -> [(argv, stdin)]; phase 'settings' -> protection FIRST, the auto switch LAST (#1370)."""
    a = lambda *x, body=None: (["gh", "api", *x], body)
    if phase == "create":
        cmds = [(["gh", "repo", "create", repo, "--public", "--description", "Software factory: tools and backlog"], None),
                a("-X", "PATCH", f"repos/{repo}", "-F", "has_issues=true", "-F", "has_wiki=false", "-F", "has_projects=false",
                  "-F", "allow_squash_merge=true", "-F", "delete_branch_on_merge=true"),
                a("-X", "PUT", f"repos/{repo}/interaction-limits", "-f", "limit=collaborators_only", "-f", "expiry=six_months"),
                a("-X", "PUT", f"repos/{repo}/actions/permissions/fork-pr-contributor-approval", "-f", "approval_policy=all_external_contributors")]
        cmds += [a("-X", "POST", f"repos/{repo}/labels", "-f", f"name={l}", "-f", f"color={LABEL_COLOR}") for l in GS.REQUIRED_LABELS + ["in-progress"]]
        return cmds
    prot = {"required_status_checks": {"strict": False, "contexts": ["tests"]}, "enforce_admins": True,
            "required_pull_request_reviews": None, "restrictions": None, "allow_force_pushes": False, "allow_deletions": False}
    return [a("-X", "PUT", f"repos/{repo}/branches/main/protection", "--input", "-", body=json.dumps(prot)),
            a("-X", "PATCH", f"repos/{repo}", "-F", "allow_auto_merge=true")]

def refusal(repo, settings_only):
    """-> '' when the state is the expected one, else why not (nothing is changed)."""
    owner = repo.split("/")[0]
    rc, me = read_json("user")
    if not isinstance(me, dict) or not me.get("login"): return "cannot read who gh is logged in as (gh auth status)"
    if me["login"].lower() != owner.lower(): return f"gh is logged in as another account than {owner}"
    rc, r = read_json(f"repos/{repo}")
    if not settings_only:
        if rc == 0 and r: return f"{repo} already exists: nothing changed (after the first import use --settings-only)"
        return ""
    if not isinstance(r, dict) or rc: return f"{repo} does not exist yet: run phase 1 first"
    if r.get("private"): return f"{repo} is private: expected the public repo"
    rc, b = read_json(f"repos/{repo}/branches/main")
    if rc or not b: return f"{repo} has no `main` yet: do the first import (executor), then run again"
    return ""

def save_backup(repo, phase, now=None):
    """The state found before any change (settings JSON of the repo, or 'absent') -> a file the owner can look at."""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    rc, r = read_json(f"repos/{repo}")
    p = BACKUP_DIR / f"create-repo-{repo.replace('/', '.')}-{phase}-{time.strftime('%Y%m%d-%H%M%S', time.localtime(now))}.json"
    p.write_text(json.dumps({"repo": repo, "phase": phase, "found": r if rc == 0 else "absent"}, indent=1), encoding="utf-8")
    return p

def undo_text(repo, phase):
    if phase == "create": return f"UNDO: gh repo delete {repo} --yes   (the repo is new and empty; needs `gh auth refresh -s delete_repo` once)"
    return f"UNDO: gh api -X DELETE repos/{repo}/branches/main/protection ; gh api -X PATCH repos/{repo} -F allow_auto_merge=false"

def main(argv=None, out=print):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], allow_abbrev=False)
    ap.add_argument("--repo", required=True, help="OWNER/NAME of the fresh repo"); ap.add_argument("--settings-only", action="store_true")
    ap.add_argument("--check", action="store_true", help="dry run: change nothing, print the plan")
    a = ap.parse_args(argv)
    phase = "settings" if a.settings_only else "create"
    why = refusal(a.repo, a.settings_only)
    if why: out(f"REFUSED: {why}. Nothing changed."); return 2
    cmds = commands(a.repo, phase)
    out(f"{'DRY RUN: would run' if a.check else 'Running'} ({phase}) for {a.repo}:")
    for c, _ in cmds: out("  " + " ".join(c))
    out(undo_text(a.repo, phase))
    if a.check: out("dry run: nothing was changed"); return 0
    out(f"backup of the found state: {save_backup(a.repo, phase)}")
    fails, protected = 0, None
    for c, body in cmds:
        if "allow_auto_merge=true" in c and not protected:
            fails += 1; out("the auto switch was NOT turned on: the branch rule call did not succeed"); continue
        rc, o = EXEC(c, body)
        if "branches/main/protection" in " ".join(c): protected = rc == 0
        if rc and "already_exists" not in (o or ""): fails += 1; out(f"FAILED rc {rc}: {' '.join(c[:4])} (no output shown)")
    out(f"done with {fails} failure(s)")
    if phase == "create": out("next: the executor imports the first commit; then run again with --settings-only")
    GS.RUN = READ
    chk = GS.check_infra(a.repo, out=out)
    return 1 if fails else (chk if phase == "settings" else 0)   # phase 1: the rule is still missing, that is expected

if __name__ == "__main__": sys.exit(main())
