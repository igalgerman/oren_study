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

def any_started(runs):
    """#4232: True when any recent run started (not a startup_failure), whatever its state: Actions itself is running."""
    return any(r.get("conclusion") != "startup_failure" for r in runs or [])

def _names(startup):
    out = {}
    for x in startup or []:
        n = x[1] if isinstance(x, (list, tuple)) and len(x) > 1 else "?"
        out[n] = out.get(n, 0) + 1
    return ", ".join(f"{n} x{c}" for n, c in sorted(out.items()))

def head_text(no_suite, heads):
    """#4232: one line for PR heads with no check suite while other runs start fine: names the PR and head and the action."""
    return "; ".join(f"PR #{n} head {str((heads or {}).get(str(n)) or (heads or {}).get(n) or '?')[:8]} has no GitHub Actions check suite while other runs start normally" for n in no_suite) + ". Re-trigger the checks of " + ("that head" if len(no_suite) == 1 else "those heads") + " (update the branch so the PR gets a new head)."

def new_heads(no_suite, heads, told):
    """#4232: the PRs in no_suite whose (PR, head sha) was not told yet; adds every pair to the set `told`. Same head twice = once, a new head = again."""
    heads = heads or {}
    new = [n for n in no_suite if (n, heads.get(str(n))) not in told]
    told.update((n, heads.get(str(n))) for n in no_suite)
    return new

def load_told(runs_dir):
    """#4349: the (PR, head) pairs already alarmed, read back after a watchdog restart ({} on any problem)."""
    try: return {(int(n), h) for n, h in json.loads((runs_dir / "actions_told.json").read_text(encoding="utf-8"))}
    except Exception: return set()

def save_told(told, runs_dir):
    try: (runs_dir / "actions_told.json").write_text(json.dumps(sorted(told, key=str)[-200:]), encoding="utf-8")
    except OSError: pass

def alarm_text(no_suite, startup, others_ok=False, started=False, heads=None):
    if not no_suite and not startup: return ""
    if no_suite and not startup and started: return head_text(no_suite, heads)   # #4232: only some heads lack a suite, Actions runs elsewhere: not "nothing can merge"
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
    r = read_full(now, get)
    return r["no_suite"], r["startup"], r["others_ok"]

def _rest_prs(get):
    """Fallback when the bulk read cannot supply live mergeability."""
    # Conflicting PRs do not start pull_request workflows. An unreadable PR
    # is also left out of this pass (#3590).
    live = []
    for p in get("pulls?state=open&per_page=30") or []:
        d = get(f"pulls/{p['number']}")
        if d is None or d.get("mergeable_state") == "dirty" or d.get("mergeable") is False:
            continue
        live.append({**p, "head": d.get("head") or p.get("head"),
                     "updated_at": d.get("updated_at") or p.get("updated_at")})
    return live


def read_full(now, get, *, open_prs=None, commit_dates=None):
    """Read Actions health. open_prs() can supply a live bulk list with mergeability.
    commit_dates keeps only immutable commit timestamps, keyed by full head SHA.
    Return no_suite PR numbers, startup failures, others_ok, started and the
    heads of PRs without suites. An unreadable response is unknown (#3590)."""
    try:
        rows = open_prs() if open_prs is not None else None
        if rows is None:
            prs = _rest_prs(get)
        else:
            prs = [{"number": p["number"], "head": {"sha": p["headRefOid"]}, "updated_at": p.get("updatedAt")}
                   for p in rows if p["mergeable"] != "CONFLICTING"]
        dates = {} if commit_dates is None else commit_dates
        if len(dates) > 300:
            dates.clear()
        for p in prs:
            sha = (p.get("head") or {}).get("sha")
            if not sha:
                continue
            at = dates.get(sha)
            if at is None:
                c = get(f"commits/{sha}")
                if c is None:
                    continue  # unreadable commit: skip the PR this pass (#3590)
                at = _epoch(((c.get("commit") or {}).get("committer") or {}).get("date") or "")
                if at is not None:
                    dates[sha] = at
            push_times = [t for t in (at, _epoch(p.get("updated_at") or "")) if t is not None]
            p["_push_at"] = max(push_times) if push_times else None
        def has_suite(sha):
            r = get(f"commits/{sha}/check-suites")
            if r is None: return None                   # #3590: timed out / skipped read: unknown, not "no suite"
            s = r.get("check_suites") or []
            return any((x.get("app") or {}).get("slug") == "github-actions" for x in s)
        runs = (get("actions/runs?per_page=20") or {}).get("workflow_runs") or []
        runs = [r for r in runs if (_epoch(r.get("created_at") or "") or 0) > now - 3600]
        ns = missing_suites(prs, has_suite, now)
        return {"no_suite": ns, "startup": startup_failures(runs), "others_ok": others_ran_ok(runs), "started": any_started(runs),
                "heads": {str(p["number"]): (p.get("head") or {}).get("sha") for p in prs if p["number"] in ns}}
    except Exception: return {"no_suite": [], "startup": [], "others_ok": False, "started": False, "heads": {}}

def write_state(no_suite, startup, now, runs_dir, others_ok=False, started=False, heads=None):
    try: (runs_dir / "actions_health.json").write_text(json.dumps({"no_suite": no_suite, "startup": startup, "others_ok": others_ok, "started": started, "heads": heads or {}, "at": now}), encoding="utf-8")
    except OSError: pass

def wait_reason(verdict, now, runs_dir):
    """The reason text a runner shows for a PR with no checks ('' = no known reason, or the state is older than STALE_S)."""
    try:
        if verdict != "none": return ""
        d = json.loads((runs_dir / "actions_health.json").read_text(encoding="utf-8"))
        if now - d.get("at", 0) > STALE_S: return ""
        return alarm_text(d.get("no_suite") or [], d.get("startup") or [], bool(d.get("others_ok")), bool(d.get("started")), d.get("heads") or {})
    except (OSError, ValueError): return ""
