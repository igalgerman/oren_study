"""#1224 System health build 3 (H12 of docs/design/1068-system-health.md, section 7.2): the automatic revert PR. Zero Claude tokens, no LLM, no play data (#786).
Called by health_regress.run for a step change with exactly ONE suspect PR. A revert PR is opened only when ALL hold:
  exactly one suspect (the caller), the metric is a safety metric (SAFETY) and red for 2 h after the step, the suspect merged less than 6 h ago,
  it is not Tier R (no `no-automerge` / `owner-merge` label, no merge-gate / workflow / secrets path), it touches only tools/runner/** (and its tests;
  not config.toml, no game code, no workflows), `git revert` applies cleanly, no later merged PR touches the same files, the suspect is not itself a
  revert, and at most one auto-revert a day.
The revert PR is an ordinary PR (labels `auto-revert`, `express`, `no-automerge`, so the owner sees it) that goes through the normal review and CI;
this job NEVER merges anything (#636: only the runner merges), never force-pushes, never touches the game. If the metric is not better 2 h after
the revert merged, the original issue is reopened with a comment (`followup`). State: the `revert` / `last_revert` keys of the dict the caller keeps."""
import sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

HOUR, DAY = 3600, 86400
SAFETY = {"Q2", "Q3", "C3", "F7", "calls_per_pass"}      # design 7.2: the safety metrics (CI fail rate, main red, lock hold, CI duration, calls per pass)
RED_FOR_S, MAX_AGE_S, WAIT_AFTER_MERGE_S, FORGET_S = 2 * HOUR, 6 * HOUR, 2 * HOUR, 2 * DAY
TIER_R_LABELS = {"no-automerge", "owner-merge"}
TIER_R_PATHS = (".github/workflows/", "tools/runner/merge.py", "tools/runner/merge_ok.py", "tools/runner/owner_q.py", "tools/runner/qwin.py",
                "tools/runner/ghauth.py", "tools/split/guards.py", "tools/runner/trust.py", "tools/runner/console_mirror.py", "tools/console/console_part.js")
LABELS = ("auto-revert", "express", "no-automerge")

def _tier_r(path):
    try:
        import runner as R                                  # the runner's own list when it can be loaded (one source of truth, #1390)
        return R.tier_r_path(path)
    except Exception:
        p = (path or "").replace("\\", "/"); return p.startswith(TIER_R_PATHS) or "secret" in p.lower()

def decide(s, id, step, m, now, st, later=()):
    """Pure. s = the suspect PR {number, sha, ts, paths, labels, subject}; -> (True, '') or (False, the first condition that failed)."""
    labels = set(s.get("labels") or [])
    paths = list(s.get("paths") or [])
    if id not in SAFETY: return False, f"{id} is not a safety metric"
    if m.get("c") != "r": return False, "the metric is not red now"
    if now - m.get("since", now) < RED_FOR_S or now - step.get("t", now) < RED_FOR_S: return False, "not red for 2 hours after the step"
    if now - s.get("ts", 0) >= MAX_AGE_S: return False, "the suspect merged more than 6 hours ago"
    if labels & TIER_R_LABELS or any(_tier_r(p) for p in paths): return False, "Tier R PR (owner gate)"
    if not paths or not all(p.startswith("tools/runner/") and p != "tools/runner/config.toml" for p in paths): return False, "touches more than tools/runner (only tools/runner and its tests, no config)"
    if "auto-revert" in labels or str(s.get("subject") or "").lstrip().lower().startswith("revert"): return False, "the suspect is itself a revert"
    if not s.get("sha"): return False, "no merge sha for the suspect"
    if any(l.get("number") != s.get("number") and l.get("ts", 0) > s.get("ts", 0) and set(l.get("paths") or []) & set(paths) for l in later or []):
        return False, "a later merged PR touches the same files"
    if now - st.get("last_revert", 0) < DAY: return False, "one a day: only one auto-revert"
    return True, ""

def _run_git(args, cwd=None):
    import subprocess
    r = subprocess.run(["git"] + list(args), cwd=cwd or str(HERE.parent.parent), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    return r.returncode, (r.stdout + r.stderr)[-300:]

def _gh(path, method="GET", fields=None):
    import json, subprocess
    cmd = ["gh", "api"] + (["-X", method] if method != "GET" else []) + [path]
    for k, v in (fields or {}).items():
        for x in (v if isinstance(v, list) else [v]): cmd += ["-f" if not isinstance(x, bool) else "-F", f"{k}={x}"]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    if r.returncode: raise RuntimeError((r.stdout + r.stderr)[:150])
    return json.loads(r.stdout) if r.stdout.strip() else {}

def default_env(later=(), repo=None, log=lambda *a: None):
    if repo is None:
        import runner as R; repo = R.REPO
    return {"git": _run_git, "gh": _gh, "repo": repo, "later": list(later), "tmp": lambda: tempfile.mkdtemp(prefix="auto-revert-"), "log": log}

def _body(s, id, step, m):
    return (f"Automatic revert (#1068, H12): metric {id} went red after PR #{s['number']} merged and has stayed red for 2 hours.\n\n"
            f"Evidence: the step change at {time.strftime('%Y-%m-%d %H:%M', time.gmtime(step['t']))} UTC, median {step['before']:.3g} before and {step['after']:.3g} after; "
            f"exactly one relevant infra PR merged within [t - 1 h, t + 30 min]; it touches only tools/runner and its tests, is not Tier R, and the revert applies cleanly "
            f"with no later PR on the same files. Current value {m.get('v')}.\n\n"
            "This PR is labelled no-automerge: review it like any other PR. The health job never merges it. If the metric is not better 2 hours after it merges, the original issue is reopened.")

def consider(s, id, step, m, now, st, env):
    """-> {opened: PR number | None, why: ''}. Runs no git or gh at all when a condition fails; an unclean revert opens nothing and removes its temp worktree."""
    ok, why = decide(s, id, step, m, now, st, env.get("later") or ())
    if not ok: return {"opened": None, "why": why}
    git, gh, repo = env["git"], env["gh"], env["repo"]
    branch, wt = f"auto-revert/{s['number']}", env["tmp"]()
    git(["fetch", "origin", "main"])
    rc, out = git(["worktree", "add", "-b", branch, wt, "origin/main"])
    if rc: return {"opened": None, "why": "unclean: worktree failed " + out[:80]}
    try:
        rc, out = git(["revert", "--no-edit", s["sha"]], wt)
        if rc:
            git(["revert", "--abort"], wt)
            return {"opened": None, "why": "unclean revert: " + out[:80]}
        rc, out = git(["push", "-u", "origin", branch], wt)
        if rc: return {"opened": None, "why": "push failed: " + out[:80]}
        pr = gh(f"repos/{repo}/pulls", "POST", {"title": f"Revert PR #{s['number']}: {id} went red (automatic, #1068)", "head": branch, "base": "main", "body": _body(s, id, step, m)})
        gh(f"repos/{repo}/issues/{pr['number']}/labels", "POST", {"labels[]": list(LABELS)})
    finally:
        git(["worktree", "remove", wt])
    st["last_revert"] = int(now)
    st["revert"] = {"pr": pr["number"], "id": id, "orig": s["number"], "issues": list(s.get("issues") or []), "opened": int(now)}
    env.get("log", lambda *a: None)(id, "auto-revert", f"PR #{pr['number']} reverts #{s['number']}")
    return {"opened": pr["number"], "why": ""}

def followup(st, ms, now, env):
    """After the revert PR merged: still red 2 h later -> reopen the original issue(s) with a comment, once. A revert PR that never merges is forgotten
    after 2 days. env: pr_merged_at(n) -> ts | None, reopen(issue, text)."""
    r = st.get("revert")
    if not r: return
    merged = env["pr_merged_at"](r["pr"])
    if not merged:
        if now - r.get("opened", now) > FORGET_S: st.pop("revert", None)
        return
    if now - merged < WAIT_AFTER_MERGE_S: return
    if (ms.get(r["id"]) or {}).get("c") == "r":
        for n in r.get("issues") or [r["orig"]]:
            env["reopen"](n, f"Automatic revert PR #{r['pr']} (#1068, H12) merged 2 hours ago but metric {r['id']} is still red: the revert did not help, so PR #{r['orig']} was probably not the cause. Look at the metric again.")
        env.get("log", lambda *a: None)(r["id"], "auto-revert", f"no improvement after PR #{r['pr']}: issue reopened")
    st.pop("revert", None)

if __name__ == "__main__":
    print(__doc__.splitlines()[0]); sys.exit(2)
