"""The end of a fix round (#4912: code beside runner.py; runner's names are read through _R() at call time)."""
import json, sys
import precheck

def _R(): return sys.modules["runner"]

__all__ = ['fix_no_push_msg', 'fix_premerge', 'fix_moot', 'head_pass', 'fix_passed', 'shared_fix_wait']

def fix_no_push_msg(pr, br, sha):
    """#4033: the BLOCKED text when a fix round said DONE but the PR's head did not move: names the PR and its head branch."""
    return (f"the fix round said DONE, but PR #{pr} (head branch {br}, head {(sha or '')[:7]}): the fix round pushed no new commit and changed neither the PR description nor a label: "
            "the fix may have gone to another branch; not repeated, no new review (#4032, #4180, #4033)")

def fix_premerge(n, pr, br, update=None, log=None):
    """#4355: a clean merge of main is done by script (mech_update, no model) BEFORE any fix model run, so no fix round is spent only for it.
    -> 'merged' | 'current' | 'conflict' (the fix run resolves it, with its points) | 'failed'. Never raises."""
    try:
        rc, _out, new = (update or _R().mech_update)(pr, br, log, **_R().urgent_kw(n))
        return "merged" if new and not rc else "conflict" if rc == 2 else "failed" if rc else "current"
    except Exception as e:
        _R().log_line(f"{_R().now()} #{n}: fix pre-merge of main failed ({e!r}); the fix round goes on")
        return "failed"

def fix_moot(n, pr, verdict, res, before, sha, log=None):
    """#5600: True when a fix round for a pre-check "CI check failed" found nothing to change and CI on the current head is green now: the points are gone, so the run
    goes on to the review instead of STUCK. `before` / `sha` = pr_state_live / head before the round. Reviewer points, a QUESTION or a moved PR = False. Never raises."""
    R = _R()
    __import__("fixlock").end(pr, n)      # #5913: called after every review-fix round (cloud, local, by script): its shared-PR claim is closed
    try:
        if not (precheck.is_bounce(verdict) and precheck.ci_rule_fix(verdict) and res.startswith(("RESULT: DONE", "RESULT: STUCK"))): return False
        state = R.pr_state_live(pr) if before else R.head_oid_live(pr)
        if not state or state != (before or sha): return False
        if R.wait_tools_green(n, pr, log=log) != "green": return False
        rc, out = R.pr_rest.view(pr, R.cur_repo(), ["statusCheckRollup"], lambda c: R.gh(*c[1:], log=log))
        if rc or not precheck.ci_green(json.loads(out)): return False
        R.log_to(log, f"[runner] #5600 #{pr}: the fix round found nothing to change and CI on the head is green: the review starts")
        return True
    except Exception as e:
        R.log_to(log, f"[runner] #5600 #{pr}: CI not read after the fix round: {e!r}"); return False

def head_pass(pr, since="", log=None):
    """#5892: (head sha, review text) when the newest verdict on the PR's CURRENT head is a review PASS / PASS-NOTES and its tester did not fail it, else None. Read from GitHub
    itself (REST), never the shared cache: a cached copy with old comments started fix rounds on approved heads. `since` (ISO UTC): only a PASS made after it counts
    (a FIX of this run is newer than an older PASS). Unreadable = None (the fix round goes on as before). Never raises."""
    R = _R()
    try:
        rc, out = R.pr_rest.view(pr, R.cur_repo(), ["number", "headRefOid", "commits", "comments"], lambda c: R.gh(*c[1:], log=log))
        pj = {} if rc else json.loads(out)
        if not pj.get("headRefOid") or not pj.get("commits"): return None
        if since: pj["comments"] = [c for c in pj.get("comments") or [] if c.get("createdAt", "") >= since]
        info = R.pr_resume_info(pj)
        step, verdict = R.resume_of({**info, "pr": None} if since else info)      # no PR number = the review log (it has no order against `since`) is not asked
        if step != "merge": return None
        R.log_to(log, f"[runner] #5892 #{pr}: head {pj['headRefOid'][:7]} already has its review PASS: no fix round, on to CI and merge")
        return pj["headRefOid"], (info["review"] if info["verdict"] else "") or verdict
    except Exception as e:
        R.log_to(log, f"[runner] #5892 #{pr}: the verdict of the head was not read: {e!r}"); return None

def fix_passed(pr, res, before, sha, since="", log=None):
    """#5892: head_pass of a PR whose fix round (said DONE or STUCK) changed nothing: the head is passed, so the run goes on to CI and merge instead of STUCK. Else None."""
    if not res.startswith(("RESULT: DONE", "RESULT: STUCK")): return None
    R = _R()
    state = R.pr_state_live(pr) if before else R.head_oid_live(pr)
    return head_pass(pr, since, log) if state and state == (before or sha) else None

def shared_fix_wait(n, pr, log=None, ended=None, sleep=None):
    """#5913: PR `pr` fixes several issues and another one holds the fix run of this head: wait, with no model start and no lane, until that round
    is over and the head moved (or the PR closed). No time limit, so never STUCK. -> True when it waited (review again); False = this issue holds the head."""
    if not pr: return False
    R = _R()
    import fixlock
    other = fixlock.claim(pr, R.head_oid_live(pr), n)
    if other is None: return False
    line = f"[runner] #5913 #{n}: the fix run of PR #{pr} belongs to #{other}: waiting for its push, no model start"
    R.log_to(log, line) if log else R.log_line(f"{R.now()} {line}")
    was = R._pass_file(n).exists()
    R.mark_pass(n)
    try:
        while True:
            if ended and ended(): raise R.Ended("shared fix wait")
            (sleep or R.poll_sleep)(R.POLL_S)
            head = R.head_oid_live(pr)
            if head and fixlock.holder(pr, head, n) is None: return True
            if not R.pr_is_open(pr): return True
    finally:
        if not was: R.clear_pass(n)
