"""#860 cloud-watch: the watchdog checks that only read and write GitHub, run in GitHub Actions (.github/workflows/cloud-watch.yml,
every 10 min), so they keep working with the PC off. Plain gh only: no herdr, no .runs from the PC. State that must persist lives
on GitHub itself (a marker line in a comment), so a fresh runner every time is fine.
Checks (each one is the existing module, run through an injected gh):
  conflicts  an open PR that conflicts with main and has auto-merge or a review PASS is LISTED once per head (one PR comment).
             cloud-watch never starts a session: the PC runner starts the resolve (conflicts.py, #262), or a cloud trigger (#853).
  stuck      an open issue with no live state for STUCK_H+ gets ONE alarm comment + needs-orchestrator (stuck.py, #280).
  parked     closed batch -> its open members get ready-for-agent back; a due polish list is promoted (parked.py, #282).
  due        a passed 'Due: YYYY-MM-DD HH:MM' line -> ONE 'Due reached' comment (due.py, #241). `owner` issues stay with the PC
             (their reminder is an owner question popup, which needs the PC).
The PC watchdog skips what cloud-watch did in the last FRESH_MIN minutes (fresh()): due (except `owner` issues), the STUCK alarm,
and the parked actions (it keeps the parked alarms). Conflict resolves keep starting on the PC: only the PC can start a session.
Config `cloud_watch = true|false` (tools/runner/config.toml): false = cloud-watch does nothing and the PC never skips.
Usage: python3 tools/runner/cloudwatch.py      (needs GH_TOKEN; exit 1 when GitHub is unreadable)"""
import json, re, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runner as R
import conflicts as CF
import due as DU
import parked as PK
import stuck as ST
import owner_q as OQ

FRESH_MIN = 15                      # the PC skips a check cloud-watch ran this recently
WORKFLOW = "cloud-watch.yml"
CONFLICT_MARK = "<!-- cloud-watch:conflict {head} -->"
STUCK_MARK = "<!-- cloud-watch:stuck -->"

def enabled(cfg=None):
    """Config `cloud_watch`: true = on; false or missing = off (the PC does everything, as before #860)."""
    return bool((R.CFG if cfg is None else cfg).get("cloud_watch", False))

def _epoch(s):
    return PK.epoch(s)

def fresh(gh, now=None, enabled=None, minutes=FRESH_MIN):
    """True when the latest SUCCESSFUL cloud-watch run finished within `minutes`. Off / gh error / no run -> False (the PC runs the check)."""
    if enabled is None: enabled = globals()["enabled"]()
    if not enabled: return False
    rc, out = gh("run", "list", "--workflow", WORKFLOW, "--status", "success", "--limit", "1", "--json", "updatedAt")
    if rc: return False
    try: rows = json.loads(out or "[]")
    except ValueError: return False
    t = _epoch(rows[0].get("updatedAt")) if rows else None
    return t is not None and 0 <= (now or time.time()) - t <= minutes * 60

# ---------- real gh (Actions): the repo from config, no ghcache, no App token ----------
def _sh(cmd, input=None):
    try:
        p = subprocess.run(cmd, input=input, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=40)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 124, str(e)
    return p.returncode, (p.stdout or "") + (p.stderr or "")

def real_gh(*a, input=None): return _sh(["gh", *a, "--repo", R.REPO], input)
def real_api(*a): return _sh(["gh", "api", *a])

# ---------- the checks ----------
def _posted(comments, mark):
    return any(mark in (c.get("body") or "") for c in comments or [])

def check_conflicts(gh, log):
    """-> PR numbers listed now. One comment per PR head (the marker); nothing is started."""
    prs = CF._list(gh)
    if prs is None: return None
    listed = []
    for a in CF.decide(prs, set(), set(), {}):
        if a["do"] != "start": continue
        p = next(x for x in prs if x["number"] == a["pr"])
        mark = CONFLICT_MARK.format(head=p.get("headRefOid"))
        if _posted(p.get("comments"), mark): continue
        body = (f"Cloud-watch (#860): this PR conflicts with main and has auto-merge or a review PASS (issue #{a['n']}). "
                "It needs a resolve run: the runner starts it (cloud-watch starts no sessions).\n" + mark)
        if gh("pr", "comment", str(a["pr"]), "--body", body)[0] == 0:
            listed.append(a["pr"]); log(f"conflict: PR #{a['pr']} listed")
    return listed

def owner_questions(issues, api, log):
    """Issue numbers with an open owner question, read from the pinned 'Questions for the owner' issue; None when unreadable."""
    q = next((i["number"] for i in issues if i["state"] == "OPEN" and i.get("title") == OQ.TITLE), None)
    if q is None: return set()
    cs = PK.list_comments(q, api)
    if cs is None: return None
    return {int(r[1:]) for r in (OQ.issue_ref(x.get("window") or x.get("source")) for x in OQ.open_questions(cs)) if r}

def check_stuck(gh, api, issues, prs, now, log):
    qs = owner_questions(issues, api, log)
    if qs is None: log("stuck: owner questions unreadable, skipped"); return []
    done = []
    for n, h, missing in ST.stuck(issues, prs, qs, now):
        rc, out = gh("issue", "view", str(n), "--json", "comments")
        if rc or _posted(json.loads(out or "{}").get("comments"), STUCK_MARK): continue
        text = f"Cloud-watch (#860, #280): no live state for {h} h, missing: {missing}. Give it a label, an owner question or a batch.\n" + STUCK_MARK
        if gh("issue", "comment", str(n), "--body", text)[0]: continue
        gh("issue", "edit", str(n), "--add-label", "needs-orchestrator")
        done.append(n); log(f"stuck: #{n} ({h} h, missing: {missing})")
    return done

def run(gh=None, api=None, now=None, log=print):
    """One pass of every check -> {conflicts, stuck, parked, due}, or None when GitHub is unreadable."""
    gh, api, now = gh or real_gh, api or real_api, now or time.time()
    got = PK.fetch(gh)
    if got is None: log("cloud-watch: GitHub unreadable"); return None
    issues, prs = got
    out = {"conflicts": check_conflicts(gh, log) or []}
    out["stuck"] = check_stuck(gh, api, issues, prs, now, log)
    qs = owner_questions(issues, api, log)
    out["parked"] = PK.tick(gh=gh, tell=log, log=log, now=now, questions=lambda: qs if qs is not None else None, st={}, api=api) or []
    out["due"] = DU.tick(gh=gh, tell=log, log=log, now=now, ask=lambda *a: None, st={}, scope="plain") or []
    return out

def main():
    if not enabled(): print("cloud_watch = false: nothing to do"); return 0
    out = run()
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out is not None else 1

if __name__ == "__main__":
    sys.exit(main())
