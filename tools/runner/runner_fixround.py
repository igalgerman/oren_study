"""The end of a fix round (#4912: code beside runner.py; runner's names are read through _R() at call time)."""
import json, sys
import precheck

def _R(): return sys.modules["runner"]

__all__ = ['fix_no_push_msg', 'fix_moot']

def fix_no_push_msg(pr, br, sha):
    """#4033: the BLOCKED text when a fix round said DONE but the PR's head did not move: names the PR and its head branch."""
    return (f"the fix round said DONE, but PR #{pr} (head branch {br}, head {(sha or '')[:7]}): the fix round pushed no new commit and changed neither the PR description nor a label: "
            "the fix may have gone to another branch; not repeated, no new review (#4032, #4180, #4033)")

def fix_moot(n, pr, verdict, res, before, sha, log=None):
    """#5600: True when a fix round for a pre-check "CI check failed" found nothing to change and CI on the current head is green now: the points are gone, so the run
    goes on to the review instead of STUCK. `before` / `sha` = pr_state_live / head before the round. Reviewer points, a QUESTION or a moved PR = False. Never raises."""
    R = _R()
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
