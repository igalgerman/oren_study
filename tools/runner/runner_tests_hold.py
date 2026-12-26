"""#5544: a review held for still-pending tests resumes by itself. The run ends as a wait (hold file `tests_hold` for the PR head, no label, lane free);
a later pass starts the review when the checks finished; after a long limit one alarm says how long the CI queue is. runner.py re-exports every name here
(`from runner_tests_hold import *`); names of runner are read through _R() at call time. Tests: test_5544_pending_tests.py."""
import json, sys

def _R(): return sys.modules["runner"]

__all__ = ['TESTS_HOLD_ALARM_S', 'TESTS_HOLD_RECHECK_S', 'tests_wait', 'ci_queue', 'held_tests']

TESTS_HOLD_ALARM_S = 3 * 3600      # checks still not done after this long: one alarm
TESTS_HOLD_RECHECK_S = 60          # several start checks of one pass share one live read

def tests_wait(n, lane, e, log):
    """A run that ends on still-pending tests (TestsPending) holds the issue for its head and releases the lane."""
    R = _R()
    (R.RUNS / str(n)).mkdir(parents=True, exist_ok=True)
    R._resume_file(n, "tests_hold").write_text(json.dumps({"pr": e.pr, "sha": R.head_oid_live(e.pr), "repo": R.cur_repo(), "since": R.time.time()}), encoding="utf-8")
    R.stat(n, lane, "waiting", why="tests")
    R.set_labels(n, add=["ready-for-agent"], remove=["in-progress"])
    R.log_to(log, f"[runner] {e}: held until the checks finish (#5544)")
    return f"WAITING: {e} (the review starts when the checks finish)"

def ci_queue(repo):
    """'<n> queued, <m> running' workflow runs of `repo` ('?' = unreadable)."""
    def count(status):
        rc, out = _R().gh("api", f"repos/{repo}/actions/runs?status={status}&per_page=1")[:2]
        try: return int(json.loads(out)["total_count"]) if rc == 0 else "?"
        except (ValueError, KeyError, TypeError): return "?"
    return f"{count('queued')} queued, {count('in_progress')} running"

def held_tests(n, info):
    """True while issue n waits for the test checks of the same PR head. A finished check set, a known new head or a confirmed closed PR releases the hold.
    An incomplete lookup keeps the hold and its alarm clock; #5314: it read no checks, so it never answers a complete one inside TESTS_HOLD_RECHECK_S. After TESTS_HOLD_ALARM_S one alarm gives the length of the CI queue."""
    R = _R()
    f = R._resume_file(n, "tests_hold")
    try: h = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError): return False
    sha = (info or {}).get("sha")
    if sha and h.get("sha") and sha != h["sha"]: f.unlink(missing_ok=True); return False
    if R.time.time() - h.get("checked", 0) < TESTS_HOLD_RECHECK_S and (h.get("complete", True) or not sha): return True
    repo = h.get("repo") or R.cur_repo()
    try:
        fields = ["state", "isDraft"]
        if sha: fields += ["headRefOid", "statusCheckRollup"]
        rc, out = R.pr_rest.view(h["pr"], repo, fields, lambda c: R.gh(*c[1:]))
        if not rc:
            pr = json.loads(out)
            if pr.get("state") in ("CLOSED", "MERGED") or pr.get("isDraft"):
                f.unlink(missing_ok=True)
                return False
            if sha and pr.get("headRefOid") == sha and isinstance(pr.get("statusCheckRollup"), list):
                if not R.precheck.tests_pending(pr):
                    f.unlink(missing_ok=True)
                    return False
                h["sha"] = sha
    except Exception as e: R.log_line(f"#{n}: checks of held PR #{h.get('pr')} not read (#5544): {type(e).__name__}: {e}")
    h["checked"], h["complete"] = R.time.time(), bool(sha)
    waited = h["checked"] - h.get("since", h["checked"])
    if waited >= TESTS_HOLD_ALARM_S and not h.get("alarmed"):
        h["alarmed"] = True
        msg = f"#{n}: the tests of PR #{h.get('pr')} are still not done after {int(waited // 3600)} h; CI queue of {repo}: {ci_queue(repo)} workflow runs (#5544). The review starts by itself when they finish."
        R.log_line(msg); R.tell_orchestrator(msg)
    f.write_text(json.dumps(h), encoding="utf-8")
    return True
