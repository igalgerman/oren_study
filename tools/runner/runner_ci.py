"""Runner CI wait and head-branch read (#4912 split, #5829): what the runner does when GitHub is only slow or busy: checks still queued, a refused read, a conflict that is already
merged. None of these is a failure of the task. runner.py re-exports every name here (`from runner_ci import *`); names the tests patch on runner are read through _R() at call
time (test_runner_split.py checks it). Tests: test_runner.py, test_fix_pr_binding.py, test_head_moved.py, test_5523_scenarios.py (queued_ci, empty_branch_read)."""
import json, re, sys
import precheck

def _R(): return sys.modules["runner"]

__all__ = ['ci_verdict', 'failed_checks', 'merge_grace', 'ci_merge', 'ci_rerunner', 'parse_checks', 'read_refused', 'pr_gone', 'pr_branch', 'run_branch', 'merge_only_done']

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
