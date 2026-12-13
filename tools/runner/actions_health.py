"""#2856: GitHub Actions health. 7 Dec 2026: Actions made no runs for PR heads and merge runs ended in startup_failure; nothing named it.
Alarm when an open PR head has no github-actions check suite 15 min after the push, or a workflow run ended in startup_failure: nothing can merge.
`read` (watchdog, every 5 min) writes .runs/actions_health.json; the runner's CI wait shows `wait_reason` when a PR has no checks. Pure, never raise."""
import json, time
from datetime import datetime

GRACE_S = 900
STALE_S = 1800

def missing_suites(prs, has_suite, now):
    """-> PR numbers whose head was pushed over GRACE_S ago (pr['_push_at'], epoch) and has no github-actions check suite (has_suite(sha) -> True/False, or None = unreadable (#3590: unknown is never "no suite"))."""
    out = []
    try:
        for p in prs or []:
            at = p.get("_push_at")
            if at is not None and now - at > GRACE_S and has_suite((p.get("head") or {}).get("sha")) is False: out.append(p["number"])
    except Exception: pass
    return out

def startup_failures(runs):
    """-> [[run id, workflow name]] of the runs that ended in startup_failure (#3177: the name says which workflow)."""
    return [[r.get("id"), r.get("name") or "?"] for r in runs or [] if r.get("conclusion") == "startup_failure"]

def others_ran_ok(runs):
    """#3177: True when a run of a workflow that did not fail to start succeeded in the same window (Actions itself works)."""
    return any(r.get("conclusion") == "success" for r in runs or [])

def _names(startup):
    out = {}
    for x in startup or []:
        n = x[1] if isinstance(x, (list, tuple)) and len(x) > 1 else "?"
        out[n] = out.get(n, 0) + 1
    return ", ".join(f"{n} x{c}" for n, c in sorted(out.items()))

def alarm_text(no_suite, startup, others_ok=False):
    if not no_suite and not startup: return ""
    parts = []
    if no_suite: parts.append("PR heads with no GitHub Actions check suite after 15 min: " + ", ".join(f"#{n}" for n in no_suite))
    if startup: parts.append(f"workflow(s) ended in startup_failure: {_names(startup)}")
    if not no_suite and others_ok:                       # #3177: other workflows ran green: one workflow is broken, merging is not blocked
        return "One workflow fails to start, other workflows run fine. " + "; ".join(parts) + ". Check that workflow's file and the Actions settings."
    return "GitHub Actions is not running checks, nothing can merge. " + "; ".join(parts) + ". Check GitHub status, billing and the Actions settings."

def _epoch(s):
    try: return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except Exception: return None

def read(now, get):
    """get(path) -> parsed JSON or None (repo REST API). -> (no_suite PR numbers, [[run id, workflow]] of startup_failure runs, others_ok); unreadable -> ([], [], False)."""
    try:
        prs = get("pulls?state=open&per_page=30") or []
        live = []
        for p in prs:                                   # GitHub starts no pull_request workflows for a PR with merge conflicts: not an Actions fault
            d = get(f"pulls/{p['number']}")
            if d is None: continue                      # #3590: an unreadable read is unknown, the PR is left out of this pass
            if d.get("mergeable_state") == "dirty" or d.get("mergeable") is False: continue
            p["updated_at"] = d.get("updated_at") or p.get("updated_at"); live.append(p)
        prs = live
        for p in prs:
            c = get(f"commits/{p['head']['sha']}")
            if c is None: p["_push_at"] = None; continue  # #3590: unreadable commit read: left out
            at = [t for t in (_epoch(((c.get("commit") or {}).get("committer") or {}).get("date") or ""), _epoch(p.get("updated_at") or "")) if t]
            p["_push_at"] = max(at) if at else None      # the commit may be old when pushed: the later of commit date and PR update
        def has_suite(sha):
            r = get(f"commits/{sha}/check-suites")
            if r is None: return None                   # #3590: timed out / skipped read: unknown, not "no suite"
            s = r.get("check_suites") or []
            return any((x.get("app") or {}).get("slug") == "github-actions" for x in s)
        runs = (get("actions/runs?per_page=20") or {}).get("workflow_runs") or []
        runs = [r for r in runs if (_epoch(r.get("created_at") or "") or 0) > now - 3600]
        return missing_suites(prs, has_suite, now), startup_failures(runs), others_ran_ok(runs)
    except Exception: return [], [], False

def write_state(no_suite, startup, now, runs_dir, others_ok=False):
    try: (runs_dir / "actions_health.json").write_text(json.dumps({"no_suite": no_suite, "startup": startup, "others_ok": others_ok, "at": now}), encoding="utf-8")
    except OSError: pass

def wait_reason(verdict, now, runs_dir):
    """The reason text a runner shows for a PR with no checks ('' = no known reason, or the state is older than STALE_S)."""
    try:
        if verdict != "none": return ""
        d = json.loads((runs_dir / "actions_health.json").read_text(encoding="utf-8"))
        if now - d.get("at", 0) > STALE_S: return ""
        return alarm_text(d.get("no_suite") or [], d.get("startup") or [], bool(d.get("others_ok")))
    except (OSError, ValueError): return ""
