"""#5544: a review held for still-pending tests resumes by itself. The run ends as a wait (hold file `tests_hold` for the PR head, no label, lane free);
a later pass starts the review when the checks finished; after a long limit one alarm says how long the CI queue is. runner.py re-exports every name here
(`from runner_tests_hold import *`); names of runner are read through _R() at call time. Tests: test_5544_pending_tests.py.
#6245: the same kind of wait (hold file `tester_hold`) for a reviewed PR whose tester may not start (tester.hold). Tests: test_6245_tester_hold.py.
#6838: and (hold file `pr_hold`) for a PR with the `blocked` label, until the label comes off. Tests: test_6838_pr_hold.py."""
import json, sys
import hygiene_flags
import prio_ladder

def _R(): return sys.modules["runner"]

__all__ = ['TESTS_HOLD_ALARM_S', 'TESTS_HOLD_RECHECK_S', 'tests_wait', 'ci_queue', 'held_tests',
           'ci_queue_why', 'ci_urgent', 'urgent_kw', 'queue_holds', 'queue_refuse', 'queue_start_wait', 'queue_holds_update', 'queue_merge_hold',
           'TesterHeld', 'tester_check', 'tester_told', 'tester_wait', 'held_tester', 'hold_pr', 'hold_if_refused', 'hold_if_labelled', 'pr_held_wait','held_pr', 'test_held', '_held_file', 'wait_for_cf_tests']

TESTS_HOLD_ALARM_S = 3 * 3600      # checks still not done after this long: one alarm
TESTS_HOLD_RECHECK_S = 60          # several start checks of one pass share one live read

def ci_queue_why():
    """#5915: '' or why new starts and main-into-PR merges are paused (ci_queue.why)."""
    return __import__("ci_queue").why(_R())

def ci_urgent(n, labels=None):
    """#6427: True = task n has a label in prio_ladder.STOPPERS: the CI queue holds do not apply to it. labels None = read them; unreadable = False (held)."""
    if labels is None: labels = _R().issue_labels(n)
    return any((l.get("name") if isinstance(l, dict) else l) in prio_ladder.STOPPERS for l in labels or ())

def urgent_kw(n):
    """#6427: the extra argument of mech_update / early_update for task n: {"urgent": True} while the CI queue is long and n is urgent, else {} (no label read)."""
    R = _R()
    return {"urgent": True} if n and R.ci_queue_why() and R.ci_urgent(n) else {}

def queue_holds(n, labels=None):
    """#5915: True = the CI queue is long and n would be a new start (no PR yet). #6427: never for an urgent task."""
    R = _R()
    return bool(R.ci_queue_why()) and not R.ci_urgent(n, labels) and not R.find_pr(n)

def queue_refuse(issues, refuse):
    """#5915, #6427 (stall counts): `refuse`, plus every task that is not urgent while the CI queue is long."""
    R = _R()
    if not R.ci_queue_why(): return refuse
    labels = {i["number"]: i["labels"] for i in issues}
    return lambda n: not R.ci_urgent(n, labels.get(n)) or bool(refuse and refuse(n))

def queue_start_wait(n, labels=None):
    """#5915 (start_waits): '' or the WAITING result of a held new start. No refusal memory: the next pass starts it once the queue is short."""
    R = _R()
    if not R.queue_holds(n, labels): return ""
    why = R.ci_queue_why()
    R.set_labels(n, remove=["in-progress"]); R.log_line(f"{R.now()} #{n} not started: {why}")
    return "WAITING: " + why

def queue_holds_update(pr, log=None):
    """#5915 (mech_update): None, or its answer while the CI queue is long: a merge of main queues one more run."""
    R = _R()
    why = R.ci_queue_why()
    if not why: return None
    R.log_to(log, f"[runner] #5915 #{pr}: main not merged in. {why}")
    return 0, "held: " + why, ""

def queue_merge_hold(pr, sha, n=None):
    """#5915: while the CI queue is long a PR behind main (or unreadable) waits for the next pass: main is not merged in and it is never merged without main.
    #6427: n = the task: an urgent one does not wait here (main is merged in); with no n it is held whatever the task is."""
    R = _R()
    why = R.ci_queue_why()
    if why and not (n and R.ci_urgent(n)) and R.BEHIND_BY(pr, sha) != 0: raise R.GateUnreadable(f"PR #{pr} waits, it is behind main. {why}")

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

def wait_for_cf_tests(smoke):
    """#6247: a live check waits for the daily Cloudflare reset (no result is made up meanwhile), with one log line. -> smoke."""
    R = _R()
    from d1_meter_tick import cf_tests_resume_at
    told = False
    while smoke and (reset := cf_tests_resume_at(now=(current := R.time.time()))) is not None:
        if not told: R.log_line(f"{R.now()} live check waits: Cloudflare tests are stopped until {R.time.strftime('%Y-%m-%d %H:%M', R.time.gmtime(reset))} UTC (#6247)")
        told = True
        R.time.sleep(min(60, reset - current))
    return smoke

class TesterHeld(Exception):
    """#6245: the tester of PR `pr` may not start now: a wait (tester_wait), never a block, a fail or a pass."""
    def __init__(self, msg, pr):
        super().__init__(msg); self.pr = pr

def tester_check(pr, now):
    """Raises TesterHeld while no tester may start for PR pr; else the tester module as it is on disk (its preview address and prompt)."""
    T = _R().fresh_tester()
    if why := T.hold(pr, now):
        if "(#6245)" in why: hygiene_flags.acted("tester-hold", key=pr)      # #6336: the rule's own hold, not the #6247 stop
        raise TesterHeld(why, pr)
    return T

def tester_told(n, pr, why):
    """The one line on the PR that says why it waits: once per PR; a comment that failed is tried again at the next look."""
    R = _R(); f = R._resume_file(n, "tester_told")
    try:
        if f.exists() and f.read_text(encoding="utf-8") == str(pr): return
        if R.gh("pr", "comment", str(pr), "--body", why)[0] != 0: return
        f.parent.mkdir(parents=True, exist_ok=True); f.write_text(str(pr), encoding="utf-8")
    except Exception as e: R.log_line(f"#{n}: tester hold line not posted on PR #{pr} (#6245): {e!r}")

def tester_wait(n, lane, e, log):
    """A run that ends on TesterHeld holds the issue for its head, releases the lane and tells the PR why."""
    R = _R()
    (R.RUNS / str(n)).mkdir(parents=True, exist_ok=True)
    R._resume_file(n, "tester_hold").write_text(json.dumps({"pr": e.pr, "sha": R.head_oid_live(e.pr)}), encoding="utf-8")
    tester_told(n, e.pr, str(e))
    R.stat(n, lane, "waiting", why="tester hold")
    R.set_labels(n, add=["ready-for-agent"], remove=["in-progress"])
    R.log_to(log, f"[runner] PR #{e.pr}: no tester on a Cloudflare preview, held (#6245)")
    return f"WAITING: PR #{e.pr}: no tester on a Cloudflare preview (#6245)"

def held_tester(n, info):
    """True while issue n waits because its tester may not start. Released when the hold ended or the PR has other work: a new head, a conflict, a FIX or a TEST line.
    An unreadable PR keeps the hold."""
    R = _R(); f = R._resume_file(n, "tester_hold")
    try: h = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError): return False
    i = info or {}
    why = R.fresh_tester().hold(h.get("pr"), R.time.time())
    if (not why or (i.get("sha") and h.get("sha") and i["sha"] != h["sha"]) or i.get("mergeable") == "CONFLICTING" or R.parse_verdict(i.get("verdict"))[0] == "fix"
            or R.tester.parse_result(i.get("test"))[0] != "none"):
        f.unlink(missing_ok=True); return False
    tester_told(n, h.get("pr"), why)
    return True

def hold_pr(pr, log=None):
    """#6838: PR `pr` carries the `blocked` label: disarm an auto-merge set by hand and end the step as a wait."""
    _R().disable_auto(pr, log)
    raise _R().PrHeld(f"PR #{pr} is held by its `blocked` label", pr)

def hold_if_refused(why, pr, log=None):
    """#6838: the merge guard's refusal of a hold (merge.merge_refusal) is a wait, never rc 7."""
    if why.startswith("PR has label blocked"): hold_pr(pr, log)

def hold_if_labelled(pr, log=None):
    """#6838: for a step that ends before the merge guard. Unreadable = go on; the guard still refuses the label."""
    try:
        rc, out = _R().gh("pr", "view", str(pr), "--json", "labels", log=log)
        d = json.loads(out) if not rc else None
    except Exception as e:
        _R().log_to(log, f"[runner] #6838: labels of PR #{pr} not read: {type(e).__name__}: {e}"); d = None
    if isinstance(d, dict) and _R().precheck.held(d): hold_pr(pr, log)

def pr_held_wait(n, lane, e, log):
    """#6838: a run that ends on PrHeld (the PR's `blocked` label) holds the issue and releases the lane."""
    R = _R()
    (R.RUNS / str(n)).mkdir(parents=True, exist_ok=True)
    R._resume_file(n, "pr_hold").write_text(json.dumps({"pr": e.pr, "repo": R.cur_repo(), "checked": R.time.time()}), encoding="utf-8")
    R.stat(n, lane, "waiting", why="PR hold")
    R.set_labels(n, add=["ready-for-agent"], remove=["in-progress"])
    R.log_to(log, f"[runner] {e}: held until the label comes off (#6838)")
    return f"WAITING: {e} (goes on when the label comes off)"

def held_pr(n):
    """#6838: True while the held PR of issue n still carries the `blocked` label. The label off, or a closed / merged PR, releases the hold.
    An unreadable PR keeps it."""
    R = _R(); f = R._resume_file(n, "pr_hold")
    try: h = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError): return False
    if R.time.time() - h.get("checked", 0) < TESTS_HOLD_RECHECK_S: return True
    try:
        rc, out = R.pr_rest.view(h["pr"], h.get("repo") or R.cur_repo(), ["state", "labels"], lambda c: R.gh(*c[1:]))
        if not rc:
            pr = json.loads(out)
            if pr.get("state") in ("CLOSED", "MERGED") or not R.precheck.held(pr):
                f.unlink(missing_ok=True)
                return False
    except Exception as e: R.log_line(f"#{n}: labels of held PR #{h.get('pr')} not read (#6838): {type(e).__name__}: {e}")
    h["checked"] = R.time.time()
    f.write_text(json.dumps(h), encoding="utf-8")
    return True

def test_held(n, lookup):
    """True while issue n waits for its test checks (#5544), for a tester that may not start (#6245) or for its PR's `blocked` label (#6838). No hold file = no lookup."""
    f = _R()._resume_file
    return ((f(n, "pr_hold").exists() and held_pr(n)) or (f(n, "tests_hold").exists() and held_tests(n, lookup(n)))
            or (f(n, "tester_hold").exists() and held_tester(n, lookup(n))))

def _held_file(n):
    """#4643: True when issue n has a merge-OK, tests (#5544), tester (#6245) or PR-label (#6838) hold file (a resume of its held PR is no worker start; its GitHub read waits for the fresh picks)."""
    return any(_R()._resume_file(n, k).exists() for k in ("merge_ok_hold", "tests_hold", "tester_hold", "pr_hold"))
