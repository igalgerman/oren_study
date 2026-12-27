"""Runner CI wait and head-branch read (#4912 split, #5829): what the runner does when GitHub is only slow or busy: checks still queued, a refused read, a conflict that is already
merged. None of these is a failure of the task. runner.py re-exports every name here (`from runner_ci import *`); names the tests patch on runner are read through _R() at call
time (test_runner_split.py checks it). Tests: test_runner.py, test_fix_pr_binding.py, test_head_moved.py, test_5523_scenarios.py (queued_ci, empty_branch_read)."""
import json, re, sys
from datetime import datetime, timezone

import auto_wait, precheck

def _R(): return sys.modules["runner"]

__all__ = ['ci_verdict', 'failed_checks', 'merge_grace', 'ci_merge', 'ci_rerunner', 'parse_checks', 'read_refused', 'pr_gone', 'pr_branch', 'run_branch', 'merge_only_done',
           'red_from_main', 'integrate_with_resolve', 'main_red_checks', 'main_red_gate', 'main_red_admission']

def red_from_main(rc, checks, main_red):
    """Pure (#4842): True when a CI-red round (rc 6) fails only on checks that are also red on main now: a resolver cannot fix that; wait for main."""
    return rc == 6 and bool(checks) and set(checks) <= set(main_red or ())

def integrate_with_resolve(integrate, resolve, max_rounds=2, main_red=None):
    """integrate() -> (rc, out); resolve(files) -> True when the worker merged main in and pushed.
    rc 2 (merge conflict), 5 (push rejected / CI timeout) or 6 (CI red after one rerun, #74) -> up to max_rounds resolve rounds, each followed by a retry.
    #4842: main_red() -> names of the checks red on main; a CI-red round whose failed checks are all among them -> ('main_red', checks, out), no resolver.
    Returns ('merged', out) | ('giveup', files, out, rc) | ('failed', rc, out) | ('main_red', checks, out)."""
    files, last_rc, rounds, free = [], None, 0, 0
    while True:
        rc, out = integrate()
        if rc == 0:
            return ("merged", out)
        if rc not in (2, 5, 6):
            return ("failed", rc, out)
        files = _R().conflict_files(out) or (files if rc == last_rc else [])      # #931: never show check names of an earlier red round as conflicting files
        last_rc = rc
        if rc == 2 and (out or "").startswith("CONFLICT: main moved") and free < 2:
            free += 1; continue                      # #931: a race with another merge: integrate() merges main again mechanically first; no resolver spent
        if rc == 6 and main_red and _R().red_from_main(rc, files, main_red()):
            return ("main_red", files, out)          # #4842: the red is main's: no resolver run, the issue waits for main
        if rounds == max_rounds:
            return ("giveup", files, out, rc)
        rounds += 1
        if not resolve(files):
            return ("failed", rc, out)

def main_red_admission(n, log):
    """Run the CI guard before choosing any worker, fix or merge step."""
    R = _R()
    path = R._resume_file(n, auto_wait.MAIN_RED_STATE)
    try:
        if pr := R.find_pr(n):
            R.main_red_gate(n, pr, log, recover=True)
        else:
            path.unlink(missing_ok=True)
    except R.remote.ReadRefused as e:
        if path.is_file():
            R.set_labels(n, remove=["in-progress"])
            return f"WAITING: {e}"
    except (R.MainRedWaiting, OSError) as e:
        R.set_labels(n, remove=["in-progress"])
        R.log_to(log, f"[runner] #6273 #{n}: {e}")
        return f"WAITING: {e}"
    return ""


def main_red_checks(repo=None, *, finished=False):
    """Failed checks on main, [] for finished green CI, or None if main cannot yet be judged."""
    R = _R()
    try:
        rc, out = R.run(["gh", "api", f"repos/{repo or R.REPO}/commits/{R.BRANCH}/check-runs?per_page=100"])
        if not rc:
            from main_red import classify, is_gate
            runs = json.loads(out)["check_runs"]
            if finished and any(is_gate(c) and c.get("status") != "completed" for c in runs):
                return None
            kind, names, _ = classify({"runs": runs})
            if kind in ("red", "green"):
                return names
    except Exception:
        pass
    return None


def main_red_pr(pr, log=None):
    R = _R()
    try:
        rc, out = R.pr_rest.view(pr, R.cur_repo(), ["state", "headRefOid", "headRefName", "statusCheckRollup"], lambda c: R.gh(*c[1:], log=log))
        return json.loads(out) if not rc else {}
    except (ValueError, TypeError, R.pr_rest.ChecksUnread):
        return {}


def save_main_red_hold(path, hold):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(hold), encoding="utf-8")
    tmp.replace(path)


def retry_main_red_checks(n, pr, d, checks, path, hold, log):
    """Sync main before rerunning CI. A push already schedules CI on the new head."""
    R = _R()
    head = d["headRefOid"]
    if not hold.get("refresh"):
        branch = d.get("headRefName") or R.run_branch(n, pr)
        rc, out, new = R.mech_update(pr, branch, log)
        if rc == 2:
            # A real conflict needs normal PR handling before CI can run.
            release_main_red_hold(n, head, path)
            return
        if rc or (not new and (out or R.head_oid_live(pr) != head)):
            raise R.MainRedWaiting(f"PR #{pr}: waiting to sync current main for fresh CI")
        hold["refresh"] = new or head
        hold["reruns"] = {}
        hold["updated"] = bool(new)
        save_main_red_hold(path, hold)
        if new:
            raise R.MainRedWaiting(f"PR #{pr}: main synced, waiting for fresh CI")

    # A synced head has its own check set. On the same head, require evidence
    # that the failed jobs ran again before considering their results.
    by_key = {(c.get("workflowName") or "", c.get("name")): c for c in checks}
    ready = True
    for workflow, name, link in (() if hold["updated"] else hold["checks"]):
        check = by_key.get((workflow, name))
        if check is None and not workflow:
            check = next((c for c in checks if c.get("name") == name), None)
        current_link = (check or {}).get("detailsUrl") or (link if head == hold["head"] else "")
        match = re.search(r"/actions/runs/(\d+)", current_link)
        if not match:
            raise R.MainRedWaiting(f"PR #{pr}: cannot identify the workflow to rerun for {name}")
        run_id = match[1]
        if run_id not in hold["reruns"]:
            requested = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            # A check may already have turned green, so this workflow can
            # have no failed jobs to rerun.
            all_jobs = bool(check) and not precheck.failed_names({"statusCheckRollup": [check]})
            if R.rerun_failed(run_id, R.cur_repo(), log, all_jobs=all_jobs)[0]:
                raise R.MainRedWaiting(f"PR #{pr}: rerun for {name} has not been accepted")
            hold["reruns"][run_id] = requested
            save_main_red_hold(path, hold)
        if ((check or {}).get("startedAt") or "") < hold["reruns"][run_id]:
            ready = False
        if not check or (check.get("status") or check.get("state") or "").upper() not in precheck.DONE:
            ready = False
    if not checks or not ready or any((c.get("status") or c.get("state") or "").upper() not in precheck.DONE for c in checks):
        raise R.MainRedWaiting(f"PR #{pr}: waiting for fresh CI")
    release_main_red_hold(n, head, path)


def release_main_red_hold(n, head, path):
    R = _R()
    if not R._resume_file(n, "resume").exists():
        R.set_resume(n, "review", sha=head)
    path.unlink(missing_ok=True)


def main_red_gate(n, pr, log=None, *, data=None, recover=False, confirmed=()):
    """Remember main-only red CI in the issue's main_red_hold.json for auto-wait.
    Admission clears the hold after fresh CI, or hands a sync conflict to normal PR handling."""
    R = _R()
    path = R._resume_file(n, auto_wait.MAIN_RED_STATE)
    try: hold = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError): hold = {}
    if (hold.get("repo"), hold.get("pr")) != (R.cur_repo(), pr):
        path.unlink(missing_ok=True)
        hold = {}
    d = main_red_pr(pr, log) if data is None else data
    head = d.get("headRefOid")
    if not confirmed and (not head or d.get("state", "OPEN").upper() != "OPEN"):
        if hold: raise R.MainRedWaiting(f"PR #{pr}: waiting to read CI after main was red")
        return
    checks = R.merge_rules.latest_checks([c for c in d.get("statusCheckRollup") or []
                                        if c.get("workflowName") != R.merge_rules.OWN_WORKFLOW])
    red = confirmed or precheck.failed_names({"statusCheckRollup": checks})
    if not (red or hold): return
    main = confirmed or R.main_red_checks(R.cur_repo(), finished=bool(hold))
    if R.red_from_main(6, red, main):
        if not hold or hold.get("refresh"):
            failures = [[c.get("workflowName") or "", c.get("name"), c.get("detailsUrl") or ""]
                        for c in checks if c.get("name") in red and precheck.failed_names({"statusCheckRollup": [c]})]
            failures.extend(["", name, ""] for name in red if not any(row[1] == name for row in failures))
            save_main_red_hold(path, {"repo": R.cur_repo(), "pr": pr, "head": head, "checks": failures})
        raise R.MainRedWaiting(f"PR #{pr}: CI red only from main ({', '.join(red)})")
    if not hold: return
    if main and red and not hold.get("refresh"):
        # A PR-specific failure can be fixed even while main is red.
        path.unlink(missing_ok=True)
        return
    if not recover or main is None or main:
        raise R.MainRedWaiting(f"PR #{pr}: waiting for fresh CI after main was red")
    if hold.get("refresh") and head != hold["refresh"]:
        if head == hold["head"]:
            raise R.MainRedWaiting(f"PR #{pr}: waiting for the synced head")
        hold.pop("refresh")
    retry_main_red_checks(n, pr, d, checks, path, hold, log)


def ci_rerunner(call, say, repo, br, head, rerun_call):
    """#2939: (stamp, rerun) for ci_merge. call(cmd) -> (rc, out) for the run list; say(text) logs; head() = the PR head sha.
    stamp() = id:status:updatedAt of the FAILED run (the one rerun() picks), so a green workflow finishing is not mistaken for the rerun starting.
    rerun_call(run_id) -> (rc, out) = the rerun itself (the runner: rerun_failed).
    rerun() -> True on success, False on a failed read, missing failed run, or refusal."""
    target = {"id": None}
    def runs():
        rc, out = call(["gh", "run", "list", "--repo", repo, "--branch", br, "--limit", "30", "--json", "databaseId,status,conclusion,headSha,updatedAt"])
        if rc != 0:
            say(f"[runner] #2939: failed to read run list for {br} (exit {rc})")
            return None
        try:
            rows = json.loads(out)
        except ValueError:
            rows = None
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            say(f"[runner] #2939: failed to read run list for {br} (invalid run list JSON)")
            return None
        return rows
    def stamp():
        rs = runs()
        if rs is None: return ""
        x = next((x for x in rs if x.get("databaseId") == target["id"]), None) if target["id"] else None
        x = x or _R().pick_failed_run(rs, head())
        if x is None: return ""
        target["id"] = x.get("databaseId")
        return f"{x.get('databaseId')}:{x.get('status')}:{x.get('updatedAt')}"
    def rerun():
        rs = runs()
        if rs is None: return False
        x = _R().pick_failed_run(rs, head())
        if x is None: say(f"[runner] #2939: no failed run of {br} to rerun: the red goes to the fix round at once"); return False
        target["id"] = x.get("databaseId")
        rc, out = rerun_call(x["databaseId"])
        if rc != 0: say(f"[runner] #2939: rerun of run {x['databaseId']} REFUSED ({' '.join((out or '').split())[:160]}): not waiting for a new run"); return False
        say(f"[runner] #2939: reran the failed jobs of run {x['databaseId']}"); return True
    return stamp, rerun

def ci_verdict(checks):
    """Pure (#74): read_checks() list -> 'none' (no checks yet) | 'pending' | 'red' | 'green' | 'unread' (None: the read failed, #5949).
    A missing or pending check is never green; skipped checks are ignored."""
    if checks is None: return "unread"
    b = [(c.get("name", ""), c.get("bucket", "")) for c in checks]
    b = [x for x in b if x[1] != "skipping"]
    if not b: return "none"
    if any(x[1] in ("fail", "cancel") for x in b): return "red"
    if any(x[1] != "pass" for x in b): return "pending"
    return "green"

def failed_checks(checks):
    return [c.get("name", "?") for c in checks or [] if c.get("bucket") in ("fail", "cancel")]

def merge_grace(by_workflow, timeout_s, poll_s):
    """Pure (#862): the polls ci_merge waits for GitHub's / the workflow's own merge before the runner merges directly. Runner merge: 4 (as before);
    by_workflow (merge_where = actions): the merge workflow merges and the runner never does, so it waits for the whole CI timeout."""
    return int(timeout_s // poll_s) + 1 if by_workflow else 4

def ci_merge(get_checks, rerun, merge, sleep, timeout_s=3600, poll_s=30, max_reruns=1, stamp=None, max_stale=10, ended=None, mark=None, state=None, grace=4, pending_poll_s=None, note=None):
    """Pure decision loop (#74): wait for the PR checks, then merge. Red -> rerun the failed jobs once (flaky), still red -> send back to the worker.
    stamp() identifies the selected run and its state: after a rerun, red is ignored until it changes (the old failed run is still shown for a while).
    merge() -> True | False | 'conflict' (#160: main moved after green CI -> the caller resolves and retries).
    ended() True (#234: PR merged / issue closed elsewhere) -> ('ended',).
    #185: mark() (called once, only after the review passed) = GitHub auto-merge -> 'auto' | 'merged' (clean status: merged directly) | 'conflict' | False;
    state() -> 'merged' | 'conflict' | 'open'. With auto set, GitHub merges on green; the runner merges directly only if it stays green+open for `grace` polls.
    #344: merge()/mark() -> 'moved' (the head changed after the review) -> ('moved',): the caller checks the new head.
    #911: pending_poll_s = the poll interval while the checks are pending (60 s: the cache refreshes once a minute).
    #5829, #6056: ('timeout',) requires timeout_s in a row with no non-skipped gate checks, or timeout_s in a row of failed reads (#5949).
    Time spent with checks present counts only toward the long-wait notes (note(waited) once per timeout_s).
    #2939: rerun() -> False = no rerun started: red goes back to the worker at once (None / True = a run was started).
    Returns ('merged',) | ('red', [names]) | ('timeout',) | ('conflict',) | ('merge-failed',) | ('ended',) | ('moved',)."""
    waited, reruns, old, stale = 0, 0, None, 0
    noted, last_verdict, verdict_since = 0, None, 0
    auto = False
    if mark:
        m = mark()
        if m == "merged": return ("merged",)
        if m in ("conflict", "moved"): return (m,)
        auto = m == "auto"
    while True:
        if ended and ended():
            return ("ended",)
        if state:
            s = state()
            if s == "merged": return ("merged",)
            if s == "conflict": return ("conflict",)
        checks = get_checks()
        v = ci_verdict(checks)
        if v != last_verdict:
            last_verdict, verdict_since = v, waited
        if v == "green":
            if auto and grace > 0:
                grace -= 1; sleep(poll_s); waited += poll_s; continue     # GitHub merges it itself in a moment
            m = merge()
            return ("merged",) if m is True else (m,) if m in ("conflict", "moved") else ("merge-failed",)
        if v == "red":
            if reruns and stamp and old is not None and stamp() == old and stale < max_stale:
                stale += 1; sleep(poll_s); waited += poll_s; continue      # still the old failed run: not judged yet
            if reruns >= max_reruns:
                return ("red", failed_checks(checks))
            old = stamp() if stamp else None
            reruns += 1
            if rerun() is False: return ("red", failed_checks(checks))   # #2939: refused / nothing to rerun: no new run will start, so no waiting for one
            sleep(poll_s); waited += poll_s; continue
        if v in ("none", "unread") and waited - verdict_since >= timeout_s:
            return ("timeout",)
        if waited - noted >= timeout_s:                          # #5829: a long queue is not a failure of the task
            noted = waited
            if note: note(waited)
        w = pending_poll_s or poll_s
        sleep(w); waited += w

def parse_checks(out, repo):
    """Pure (#5829): the output of `gh pr checks --json name,bucket` -> the checks that decide the merge (gate_checks). A refused read (budget guard, rate limit, timeout) is
    'not known yet' = pending, never 'no checks'; so is a GAME PR whose gate check is not created yet while its other checks still run."""
    out = (out or "").strip()
    try: raw = json.loads(out or "[]")
    except ValueError: return [] if "no checks reported" in out else [{"name": "(checks not readable)", "bucket": "pending"}]
    c = _R().gate_checks(raw, repo)
    return c if c or ci_verdict(raw) != "pending" else [{"name": "(gate check not started)", "bucket": "pending"}]

def read_refused(rc, out):
    """Pure (#5829): did GitHub (or our budget guard) refuse this read for now: budget guard, rate limit, timeout, outage? Any other failure (404, no access) is real."""
    return bool(rc) and (rc == 124 or "budget guard" in (out or "") or _R().ghcache.rate_limited(out) or bool(_R()._GATEWAY_RE.search(out or "")))

_NO_PR_RE = re.compile(r"gh: [^\n]*\(HTTP 40[34]\)")      # gh's own error line, never a word somewhere in the answer

def pr_gone(rc, out):
    """Pure (#5851): did GitHub say 'PR not found' (404) or 'no access' (403 that is no rate limit)? Only these two are final; every other failed read may work a moment later."""
    return bool(rc) and not read_refused(rc, out) and bool(_NO_PR_RE.search(out or ""))

READ_FAILS, READ_ALARM_AT = {}, 3      # (repo, PR) -> runs in a row whose head-branch read failed; from the 3rd one the alarm goes out (alerts holds the repeats). Kept in memory: a restart counts again

def _read_failed(pr, why):
    """#5982: one more run ended because the head branch of PR `pr` could not be read. A read that never recovers (a lasting HTTP 401) is retried for ever: say so. Never raises."""
    key = (_R().cur_repo(), pr); READ_FAILS[key] = READ_FAILS.get(key, 0) + 1
    if READ_FAILS[key] < READ_ALARM_AT: return
    try: __import__("alerts").raise_alarm("HEAD-READ", f"#{pr}", f"the head branch of PR #{pr} could not be read in {READ_FAILS[key]} runs in a row ({why}): its fix round waits until the read works")
    except Exception: pass

def pr_branch(pr, fallback=None):
    """#4033: the head branch of PR `pr`, read by the PR number (never by the issue number: a second PR of the issue must not change it). Not found / no access -> fallback.
    #5829, #5851: any other failed read (an empty answer with exit 0 too) is tried remote.RETRIES times, then remote.ReadRefused (transient: the run is retried next pass).
    A TypeError / AttributeError is no failed read: old and new modules are mixed, it goes up to the full reload of #2591 (#5982).
    Every failed read is logged with its exit code and output. The read never comes from the pass memo, and after a failure not from the ETag store: both can hold the empty answer."""
    tick = _R().ghcache._TICK
    prev = getattr(tick, "nomemo", False); tick.nomemo = True
    live = ()
    try:
        for left in reversed(range(_R().remote.RETRIES)):
            try: rc, out = _R().gh("api", f"repos/{_R().cur_repo()}/pulls/{pr}", "--jq", ".head.ref", *live)
            except _R().subprocess.TimeoutExpired as e: rc, out = 124, repr(e)
            except (ValueError, OSError) as e: rc, out = 1, repr(e)
            out = out or ""
            if not rc and out.strip(): READ_FAILS.pop((_R().cur_repo(), pr), None); return out.strip()
            _R().log_line(f"head branch of PR #{pr}: read failed, exit {rc}, output {out[-300:]!r} (#5851)")
            if pr_gone(rc, out): READ_FAILS.pop((_R().cur_repo(), pr), None); return fallback
            live = ("-H", "Cache-Control: no-cache")      # a read with a header is no conditional read (ghcache.cond_plan)
            if left: _R().remote._sleep(_R().remote.retry_in(out))
    finally: tick.nomemo = prev
    why = f"exit {rc}: {out.strip()[:200] or 'empty answer'}"
    _read_failed(pr, why)
    raise _R().remote.ReadRefused(f"GitHub read refused: head branch of PR #{pr}: {why}")

def run_branch(n, pr):
    """#4033: the head branch of THIS run's PR for every fix / resolve round (review FIX, red CI, conflict): read by PR number; no such PR or no access = blocked, never the
    issue-number lookup. Any other failed read (#5829, #5851) raises remote.ReadRefused: retried next pass, not blocked."""
    if not pr: return _R().branch_of(n)
    br = _R().pr_branch(pr)
    if not br: raise _R().Blocked(f"#4033: the head branch of PR #{pr} is unreadable: no fix or resolve round starts on a guessed branch")
    return br

def merge_only_done(pr, pm, text, log=None):
    """#5829: True when the only point of the review `text` is a conflict with main and main is already in the PR: `pm` (fix_premerge) says the script merged it just now, or
    it was merged earlier and GitHub shows no conflict. Nothing is left to fix: no model round, the next review reads the head."""
    if pm not in ("merged", "current") or not precheck.conflict_only(text): return False
    if pm == "merged": return True
    rc, out = _R().pr_rest.view(pr, _R().cur_repo(), ["mergeable"], lambda c: _R().gh(*c[1:], log=log))
    try: return not rc and json.loads(out).get("mergeable") == "MERGEABLE"
    except (ValueError, AttributeError): return False
