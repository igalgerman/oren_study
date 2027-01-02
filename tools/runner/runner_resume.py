"""Resumes of an open PR (auto_resume, orphan_resumes), what its comments say about its current head (pr_resume_info), the one claim before a review start (review_start, #5578), and the review PASS and tester PASS that a main-only merge keeps (#5149). runner.py re-exports every name
here (`from runner_resume import *`); names of runner are read through _R() at call time (test_runner_split.py checks it). Tests: test_5149_test_carry.py."""
import json, os, sys
from contextlib import contextmanager
from datetime import datetime, timezone

def _R(): return sys.modules["runner"]

__all__ = ['stored_resume', 'stale_resume_merge', 'pr_resume_info', 'tester_result', 'carried_test', 'carried_verdict', 'auto_resume', 'orphan_resumes', 'record_stop', 'block_stuck', 'dead_run', 'free_dead_run', 'ORPHAN_GRACE_S', 'MAX_ORPHAN_RESUMES', 'review_start', 'fix_resume', 'head_oid_fresh', 'named_head', 'tester_stop','fresh_tester','_tester_file', 'tester_hooks', 'tester_life', 'live_tester_snapshot', 'tester_claim', 'tester_head_unchanged', 'start_cloud_tester', 'cloud_test_job', 'claimed_tester', 'remote_tester', 'tester_gate']

_CARRIED = set()      # (current head, VERDICT or TEST comment time) pairs proved main-only; only a yes is kept (a failed read is tried again)
_FETCHED = {}         # checkout -> time.monotonic() of the last fetch of main here (#5284)
MAIN_FRESH_S = 60

def review_start(n, pr, sha, who, local=False, by_head=False):
    """#5578: every review start takes ONE claim keyed by PR and diff first -> ('go' | 'held' | 'pass', key) (review_claim.take). The diff is used only while
    the PR head is still `sha` (else the claim is keyed by `sha`, so a PASS of an older head never covers a diff it did not see). Never raises."""
    R = _R()
    if by_head:
        # Scoped reviews have their own tree proof. The claim only deduplicates starts of that exact head.
        return __import__("review_claim").take(R.RUNS, pr, sha, "", who, local=local)
    try:
        diff = R.pr_diff(pr)
        if diff and R.head_oid_live(pr) != sha: diff = ""
    except Exception: diff = ""
    return __import__("review_claim").take(R.RUNS, pr, sha, diff, who, local=local)

def stale_resume_merge(issue):
    """Reason to finish a stale resume through the normal merge proof, or '' when work may remain."""
    from runner_after import _fix_round_after

    R = _R()
    n = issue["number"]
    pr, _ = R.remote.find_pr_repo(n, run=R.run, state="merged", fields="number,mergedAt")
    if not pr or not (merged_at := pr.get("mergedAt")):
        return ""
    try:
        reopened = R.reopened_at(n, 0, strict=True)
        body = issue.get("body")
        if body is None:
            rc, out = R.gh("issue", "view", str(n), "--json", "body")
            if rc:
                raise R.remote.ReadRefused(out)
            body = json.loads(out)["body"]
    except (ValueError, KeyError) as e:
        raise R.remote.ReadRefused(f"Cannot read follow-up work for #{n}: {e}") from e
    if reopened > merged_at or _fix_round_after(body, merged_at):
        return ""
    return f"PR #{pr['number']} of #{n} is merged"


def stored_resume(issue, log):
    """#6612: take the stored resume -> (step, red, sha, open PR); it skips the worker only while the PR is open. Merged with no work left: EndedMerged."""
    R = _R()
    n = issue["number"]
    if not R._resume_file(n, "resume").exists():
        return "", "", "", None
    with R.ghcache.live_prs():
        pr = R.find_pr(n)
        already_merged = "" if pr else stale_resume_merge(issue)
    step, red, sha = R.take_resume(n), R.take_resume_verdict(n), R.take_resume_sha(n)
    if step and not pr:
        R.log_to(log, f"[runner] #{n}: dropped stored {step} resume because no PR is open (#6612)")
        step = red = sha = ""
        if already_merged:
            raise R.EndedMerged(already_merged)
    return step, red, sha, pr


def fix_resume(red0, info, pr=0):
    """#1467: a resume at 'fix' re-reads the PR's own VERDICT for the head. PASS / PASS-NOTES -> ('merge', that verdict, BLUE notes text to
    post once); a fix with no FIX or TEST: FAIL line to work from -> ('review', '', ''); else ('fix', the red text, '').
    #6217: a pre-check bounce is no review and its text may be out of date (a corrected PR body moves no head) -> 'review': the loop runs the pre-check first,
    on the PR as it is now, and starts a fix round with the fresh text only when it still fails. The cached `info` may miss a newer PASS of the head (#5892), so
    GitHub itself is asked first (head_pass of `pr`): a PASS there -> 'merge', and info["sha"] becomes the head it was read from."""
    R = _R()
    v = (info or {}).get("verdict", "")
    kind, text, _ = R.parse_verdict(v)
    if R.tester.parse_result((info or {}).get("test"))[0] == "fail":
        return "fix", R.tester.fail_red(info["test"]), ""
    if kind in ("pass", "notes"): return "merge", v, (text if kind == "notes" else "")
    if R.precheck.is_bounce(v or red0):
        live = R.head_pass(pr) if pr else None
        if not live: return "review", "", ""
        info["sha"], kind, text = live[0], *R.parse_verdict(R.remote.verdict_from([live[1]])[0])[:2]
        return "merge", live[1], (text if kind == "notes" else "")
    if kind == "fix" and R.has_points(v): return "fix", v, ""           # #2618: a FIX with no point is no fix round: the review starts
    if info and "test" in info and ((red0 or "").startswith("VERDICT: FIX tester") or R.tester.parse_result(red0)[0] == "fail"):
        return "review", "", ""
    if (R.parse_verdict(red0)[0] == "fix" and R.has_points(red0)) or R.tester.parse_result((red0 or "").splitlines()[0] if red0 else "")[0] == "fail": return "fix", red0, ""
    return "review", "", ""

def _ask(body, created, new, test, own_diff=False, *, judged_head=""):
    """test(git, judged head, new, main) -> bool, asked for the head the VERDICT / TEST comment (`body`, made at `created`) judged. The judged head comes from git (the
    cached PR list has no commit ids): use the explicit judged_head when supplied, otherwise find the commit the comment belongs to. Reads in the PR's checkout (mech_root; a
    shallow one, as in the sweep of merge.yml, is completed first). For tester results, None means the diff comparison could not be made.
    #5284: review carries cache the main fetch. A tester comparison refreshes main because treating incoming main lines as PR lines could clear a FAIL."""
    try:
        R = _R()
        root, err = R.mech_root()
        if err: return None if own_diff else False
        main = f"{R.REMOTE}/{R.BRANCH}"
        def git(args):
            opts = {"timeout": 30} if own_diff else {}
            return R.run(["git", *args], cwd=str(root), **opts)[:2]
        if git(["rev-parse", "--is-shallow-repository"])[1].strip() == "true":
            if git(["fetch", "-q", "--unshallow", R.REMOTE])[0] and own_diff: return None
        want = [] if R.time.monotonic() - _FETCHED.get(str(root), -MAIN_FRESH_S) < MAIN_FRESH_S else [R.BRANCH]
        if own_diff and R.BRANCH not in want: want.append(R.BRANCH)
        if want and not own_diff: _FETCHED[str(root)] = R.time.monotonic()
        if git(["cat-file", "-e", new + "^{commit}"])[0]: want.append(new)
        if want and git(["fetch", "-q", R.REMOTE, *want])[0] and own_diff: return None
        if own_diff:
            from reviewed_head import reviewed_head
            named = judged_head or reviewed_head(body)
            if named:
                rc, old = git(["rev-parse", "--verify", named + "^{commit}"])
                if rc and len(named) == 40:
                    git(["fetch", "-q", R.REMOTE, named])
                    rc, old = git(["rev-parse", "--verify", named + "^{commit}"])
                return None if rc else test(git, old.strip(), new, main)
        rc, out = git(["log", "--first-parent", "--format=%H %ct", new, f"^{main}"])
        rows = [] if rc else [r.split() for r in out.split("\n") if r.strip()]
        old = next((h for h, t in rows if R._on_head(body, created, datetime.fromtimestamp(int(t), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), h)), "")
        if own_diff: return test(git, old, new, main) if old else None
        return bool(old) and old != new and bool(test(git, old, new, main))
    except Exception: return None if own_diff else False

def _head_carries(body, created, new):
    """True when head `new` is the head the comment judged plus merges of main only, by the test the review and the owner's yes are carried by
    (mechsync.pr_diff_unchanged)."""
    if (new, created) in _CARRIED: return True
    same = _ask(body, created, new, _R().mechsync.pr_diff_unchanged)
    if same: _CARRIED.add((new, created))
    return same

def _same_test_diff(git, old, new, main):
    if old == new: return True
    mechsync = _R().mechsync
    diffs = mechsync._own_diffs(git, old, new, main)
    if diffs is None: return None
    before, after = diffs
    return mechsync._own_lines(before) == mechsync._own_lines(after)


def tester_result(pj):
    R = _R()
    return R.tester.snapshot_status(pj, R._on_head, lambda body, at, head: _ask(body, at, head, _same_test_diff, own_diff=True))


def carried_test(pj):
    """Compatibility entry point for the tester result that applies to this PR head."""
    return tester_result(pj)["line"]


def carried_verdict(pj):
    """(VERDICT line, comment body) of the review PASS / PASS-NOTES of an older head that the current head keeps (only main was merged since, or #5719 only the runner's
    scripts changed it), else ('', ''). Only the NEWEST trusted VERDICT counts: a later FIX or PURPLE is never skipped, except a FIX whose points a script did
    completely (script_heads.fix_done). A pre-check bounce is no review (precheck.is_bounce) and is passed over."""
    import small_review
    R = _R(); SH = __import__("script_heads")
    pr = pj.get("number") or 0
    def policy(git, old, new, main):
        return small_review.carry_policy(pr, old, new, R.RUNS, R.CFG, git, main)
    def keeps(git, old, new, main):
        scoped = policy(git, old, new, main)
        return SH.keeps(git, pr, old, new, main, R.RUNS) if scoped is None else scoped
    def fixed(git, old, new, main):
        return policy(git, old, new, main) is None and SH.fix_done(git, old, new, main, R.RUNS)
    for c in reversed(R.trust.only(pj.get("comments") or [])):
        line, body = R.remote.verdict_from([c.get("body", "")])
        if not line or R.precheck.is_bounce(line): continue
        new, kind = pj.get("headRefOid", ""), R.parse_verdict(line)[0]
        if kind == "fix" and new and _ask(body, c.get("createdAt", ""), new, fixed): continue
        ok = kind in ("pass", "notes") and bool(new) and (_head_carries(body, c.get("createdAt", ""), new) or _ask(body, c.get("createdAt", ""), new, keeps))
        return (line, body) if ok else ("", "")
    return "", ""

def pr_resume_info(pj):
    """Pure but for the two carries: `gh pr view --json number,mergeable,headRefOid,commits,comments` -> {pr, mergeable, verdict, sha, review, test}.
    review = the body of the head's VERDICT comment (its TEST level line, #618); test = the applicable `TEST: PASS|FAIL` line (FAIL takes precedence). #5149: a head with no
    VERDICT / TEST line of its own keeps the older head's PASS when only main was merged since. #5680: with a green statusCheckRollup a pre-check
    FIX that only says 'CI check failed' does not hide an earlier PASS of this head."""
    R = _R()
    head = max((c.get("committedDate", "") for c in pj.get("commits") or []), default="")
    since = [c.get("body", "") for c in R.trust.only(pj.get("comments") or []) if R._on_head(c.get("body", ""), c.get("createdAt", ""), head, pj.get("headRefOid", ""))]
    line, body = R.remote.verdict_from(since)
    if R.precheck.only_ci_failed(line) and R.merge_rules.rollup_green(pj.get("statusCheckRollup")):      # #5680: the checks are green now: the 'CI failed' pre-check is out of date, a PASS of this head behind it counts
        older = R.remote.verdict_from([b for b in since if not R.precheck.only_ci_failed(R.remote.verdict_from([b])[0])])
        if R.parse_verdict(older[0])[0] in ("pass", "notes"): line, body = older
    if not line or R.precheck.is_bounce(line):      # #5149: a bounce started no review: a carried PASS beats it, else it stands
        kept = carried_verdict(pj)
        if kept[0]: line, body = kept
    return {"pr": pj.get("number"), "mergeable": pj.get("mergeable", ""), "verdict": line,
            "sha": pj.get("headRefOid", ""), "review": body, **({"held": True} if R.precheck.held(pj) else {}),"test": tester_result(pj)["line"], **({"base": pj["baseRefName"]} if pj.get("baseRefName") else {}),
            "ci_red": R.merge_rules.red_checks(R.gate_checks(pj.get("statusCheckRollup"), R.cur_repo()))}      # #3492: the GATING checks of the head that failed ([] when the rollup was not asked for); #4009: gate_checks as held_red, a red non-gating check is not due

def step_held(n, info):
    """#5279: True while the PR step that used up its brake still has the same head. #5857: the brake may be on another PR of the task than info's: that
    PR's own head counts, while it is open; a refused read = held (looked at again next pass)."""
    R = _R(); d = R.starts._read(n); head, pr = d.get("step_blocked"), d.get("step_blocked_pr")
    if not head: return False
    if not pr or pr == info["pr"]: return head == (info.get("sha") or "-")
    rc, out = R.gh("pr", "view", str(pr), "--json", "headRefOid,state")
    try: p = json.loads(out); return bool(rc) or (p["state"] == "OPEN" and p["headRefOid"] == head)
    except (ValueError, TypeError, KeyError): return True

def auto_resume(issues, lookup, set_labels, comment, tell):
    """#264, each pass: OPEN issues labelled blocked (not an owner question, not manual, not running) whose PR is open
    -> unblock and store the step (lookup(n) -> pr_resume_info or None). Max AUTO_RESUMES per issue, then it stays with the
    orchestrator (told once). #5459: at review / merge a task with an open 'Blocked by' (open_uncovered_blockers) is left alone unless its PR is red. Updates the labels in `issues` so select() can start them in this pass. -> [(n, step)]."""
    R = _R()
    import wait_labels as WL
    out = []
    for i in issues:
        n, L = i["number"], i["labels"]
        if not {"blocked", "stuck", "waiting-owner"} & set(L) or {"ready-for-human", "in-progress", "auto-wait"} & set(L): continue   # #5830: auto-wait is auto_wait.py's own mark, it lifts it
        cap = R.run_cap.limit_hold(n)                                # #5279: a limit's own hold (run cap, parked for good, day limit) may be left for a PR step
        if R.NL.no_lane(L) and not cap: continue                     # a hand manual hold is never resumed
        if WL.stops_on(R.CFG) and WL.no_restart(n, R.RUNS): continue  # #6812: a guard refusal, or a second technical failure in a row: the orchestrator's
        info = lookup(n)
        if not info or not info.get("pr") or info.get("held"): continue   # #6838: a held PR: no auto-resume, nothing counted, no comment
        if info.get("batch") or info.get("lane") not in (None, n): continue   # #1519: a batch member or a PR of another lane issue is never resumed through n; only the PR's own lane issue (a parked one stays parked)
        step, red = R.resume_of(info)
        if not step: continue
        if step in ("review", "merge") and not R.fix_due(info) and R.open_uncovered_blockers(n, i.get("body")): continue   # #5459: it still waits for an open task: stays blocked, nothing counted (#3492: a red PR still gets its run)
        if R.stack_waits(n, info): continue                          # #5066: its parent PR is unmerged: resuming would only meet the same refusal and use up the auto-resumes
        if cap and step == "fix": continue                         # #5279: a fix round is work: the limit's hold stays
        if R.starts.stays_parked(n, step, info.get("sha", "")): continue   # #5575: parked once (its fix was refused), or confirmed by the orchestrator
        if step_held(n, info): continue                              # #5279: a PR step already ran twice on this head: it waits for a new head
        if step == "fix" and R.run_cap.fix_repeats(n, info.get("sha", "")): continue   # #4032: a fix round on this head pushed nothing: it stays blocked, never a second one
        k = R._count(n, "resumes")
        if k >= R.AUTO_RESUMES and not (cap and (R.NL.no_lane(L) or "parked-final" in L)):   # #5279: the hold of a limit is left for a PR step whatever the resume count
            if not R._resume_file(n, "resume_capped").exists():
                R._resume_file(n, "resume_capped").write_text("1")
                comment(n, f"Runner: auto-resumed {k} times, still blocked; stays blocked + needs-orchestrator (PR #{info['pr']}).")
                tell(f"NEEDS YOU: #{n} still blocked after {k} auto-resumes (PR #{info['pr']}, next step {step}) - decide: fix by hand, split or close")
            continue
        if cap: R.run_cap.out_for_rereview(n, info.get("sha", ""))   # #3699: the watchdog must not read the labels going as the planner's release
        hold = ["blocked", "needs-orchestrator"] + (sorted(R.NL.NO_LANE) + ["parked-final"] if cap else [])
        R.set_resume(n, step, red, info.get("sha", ""))
        R._resume_file(n, "resumes").write_text(str(k + 1))
        set_labels(n, add=["ready-for-agent"], remove=hold)
        WL.stop_over(n, R.RUNS)
        comment(n, f"Runner (#5279): out of the limit hold for the {step} step of PR #{info['pr']} (head {info.get('sha', '')[:7]})." if cap
                   else f"Runner: auto-resume {k + 1}/{R.AUTO_RESUMES} at {step} (PR #{info['pr']} is open).")
        i["labels"] = [l for l in L if l not in hold] + ([] if "ready-for-agent" in L else ["ready-for-agent"])
        out.append((n, step))
    return out

# #1209: after a PC reboot a cloud run that died mid-flight stays in-progress with no run behind it (the lanes poller only takes ready issues).
ORPHAN_GRACE_S = 300         # an issue must look runless for this long before it is picked up (a run between two steps is not an orphan)
MAX_ORPHAN_RESUMES = 3

def record_stop(n, why, tail):
    """#6812: the record the watchdog's stop pass reads (wait_labels.stop_pass), written before the labels. -> the kind of stop, '' when the switch is off or it could not be written."""
    import wait_labels as WL
    R = _R()
    try: return WL.note_stop(n, R.redact(why), R.redact(tail), R.RUNS) if WL.stops_on(R.CFG) else ""
    except OSError: return ""

def block_stuck(n, hours):
    """#2859: the sweep that blocks an in-progress issue with no runner process (reason: run log + issue)."""
    R = _R()
    why = f"in-progress for over {hours}h with no runner process; marked blocked."
    record_stop(n, why, R.log_tail(R.RUNS / str(n) / "run.log"))
    R.set_labels(n, add=R.stuck_labels(), remove=["in-progress"])
    R.run_log_reason(n, why)
    R.gh("issue", "comment", str(n), "--body", f"Runner: {why}")

def dead_run(n):
    """#6555: the runner process of issue n died: its issue lock is still there with a dead pid (a run that ends removes it; a cloud session has none here)."""
    return _R().FileLock(f"issue-{n}")._state() == "stale"

def free_dead_run(n):
    """#6555: put issue n back in line; its dead lock goes only after the labels changed (a refused write is tried again at the next tick)."""
    R = _R()
    if R.set_labels(n, add=["ready-for-agent"], remove=["in-progress"]): R.FileLock(f"issue-{n}").path.unlink(missing_ok=True)

def orphan_resumes(issues, live, lookup, queue, log, seen, now, locked=None, where=None, tell=None, grace=ORPHAN_GRACE_S, dead=None, free=None):
    """#1209, each watchdog tick: OPEN issues labelled in-progress (cloud, not manual) with NO live run (not in `live` = the poller's lanes and run-<n> windows,
    no issue lock) whose lane PR is open and not a draft -> store the right step (review / fix / resolve / merge, same rule as #264) and hand the issue to the lanes
    poller (queue(issue)): no new worker, no new label, and it goes before any new work. Only after `grace` s of being seen runless (seen = {str(n): first time}, kept
    by the caller), at most MAX_ORPHAN_RESUMES per issue, then it stays with the orchestrator (told once). #6555: a merge step only waits and starts no worker:
    it uses no pickup and is never capped; and a LOCAL run whose process died (dead_run) goes back to ready-for-agent after the same grace (a cloud run is not:
    its worker may still work). Every pickup is one log line. -> [(n, step)]"""
    R = _R()
    locked, where = locked or (lambda n: False), where or R.where_of
    dead, free = dead or dead_run, free or free_dead_run
    out, now_orph = [], set()
    for i in issues:
        n, L = i["number"], i["labels"]
        if "in-progress" not in L or R.NL.no_lane(L) or n in live or locked(n): continue
        if where(n) != "remote":
            if dead(n):
                now_orph.add(str(n))
                if now - seen.setdefault(str(n), now) >= grace:
                    free(n); seen.pop(str(n), None)
                    log(f"#{n}: in-progress and its runner process is dead -> back in line (#6555)")
            continue
        try: info = lookup(n)
        except R.remote.ReadRefused:                                       # #5857: one refused read skips this issue only; it ended the whole step, so after a restart no run was picked up and no poller came back
            if str(n) in seen: now_orph.add(str(n))                        # unknown is not 'no longer runless': its first-seen time stays
            continue
        if R._resume_file(n, "merge_ok_hold").exists():
            try: h = json.loads(R._resume_file(n, "merge_ok_hold").read_text(encoding="utf-8"))
            except (OSError, ValueError): h = {}
            if not R.red_releases(h, info): continue                # waits for the owner's merge-OK on this head: nothing to restart (#3492: unless its checks are red; #4870: not when only main is red, the held_merge_ok rule)
            R._resume_file(n, "merge_ok_hold").unlink(missing_ok=True)
        if not info or not info.get("pr") or info.get("batch") or info.get("lane") not in (None, n): continue
        step, red = R.resume_of(info)
        if not step: continue                                              # a PURPLE owner question: never auto-resumed
        now_orph.add(str(n))
        first = seen.setdefault(str(n), now)
        if now - first < grace: continue
        k = R._count(n, "orphans")
        waits = step == "merge"      # #6555: no worker, no model: waiting is not work (#1662)
        if k >= MAX_ORPHAN_RESUMES and not waits:
            if not R._resume_file(n, "orphan_capped").exists():
                R._resume_file(n, "orphan_capped").write_text("1")
                if tell: tell(f"NEEDS YOU: #{n} in-progress with no live run and an open PR #{info['pr']}, already picked up {k} times: decide (fix by hand, split or close)")
            continue
        R.set_resume(n, step, red, info.get("sha", ""))
        if not waits: R._resume_file(n, "orphans").write_text(str(k + 1))
        queue({kk: i[kk] for kk in ("number", "labels", "title", "createdAt") if kk in i})
        seen.pop(str(n), None)
        log(f"#{n}: in-progress with no live run, PR #{info['pr']} open -> resumed at {step} ({'not counted' if waits else f'{k + 1}/{MAX_ORPHAN_RESUMES}'}, #1209)")
        out.append((n, step))
    for k in [k for k in seen if k not in now_orph and k not in {str(n) for n, _ in out}]: seen.pop(k, None)    # not runless any more: forget it
    return out


def fresh_tester():
    """#618 (#364): tester.py as it is on disk now."""
    R = _R()
    return R.fresh(R.tester, R.log_line)

def _tester_file(n): return _R().RUNS / str(n) / "tester_wait"

@contextmanager
def _waiting_for_tester(path):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass
    try: yield
    finally: path.unlink(missing_ok=True)

def head_oid_fresh(pr):
    """#6748: the head a review, a tester start or a stored PASS is tied to: read live (#4032). Only a failed live read falls back to the cached one:
    a stale sha refuses the tester, an empty one would switch its head check off."""
    R = _R()
    return R.head_oid_live(pr) or R.head_oid(pr)


def named_head(pr, sha, comment, delta_patch=None):
    """#6748: a commit that landed before the verdict, read by the reviewer: the head the verdict names (#5475), only when it is the live head; else `sha`.
    A delta review keeps `sha`: its delta was cut before the review, so a newer head's lines are not in it and a blocker on them would be dropped."""
    if delta_patch is not None: return sha
    import reviewed_head
    named, live = reviewed_head.reviewed_head(comment), _R().head_oid_live(pr)
    return live if named and live.lower().startswith(named) else sha


def tester_stop(n, level, why, moves):
    """#6748: the tester gave no verdict. The PR head has lines no review saw -> returns: the caller reviews that head (a comment, no blocked task: the
    trend watcher counts only real failures). Anything else raises Blocked, and so does a head that moved more than HEAD_MOVES_MAX times in this run
    (moves = [count])."""
    R = _R()
    if why not in R.tester.HEAD_MOVED or moves[0] >= HEAD_MOVES_MAX: raise R.Blocked(f"tester ({level}): {why[:300]}")
    moves[0] += 1
    R.gh("issue", "comment", str(n), "--body", "Runner: the PR changed after its review; reviewing the new head before the tester.")


HEAD_MOVES_MAX = 2


def tester_hooks(n, pr):
    """#1396: what a waiting tester needs from the runner: the issue comment, its signs of life (the issue's and the PR's comment counts: the tester
    posts a STATUS line on the PR), the silence after which it is dead and the one nudge before that (same numbers as the cloud worker, #1057)."""
    R = _R()
    return {"comment": lambda b: R.gh("issue", "comment", str(n), "--body", b), "life": lambda: R.tester_life(n, pr), "dead_s": R.silent_dead_s(),
            "nudge": lambda session: R.send_nudge(session, n), "nudge_s": R.NUDGE_MINUTES * 60 if R.NUDGE_MINUTES > 0 else None}

def tester_life(n, pr):
    """#1396: signature of the tester's signs of life: comment counts of the issue and the PR. Raises when GitHub cannot be read (no news, never death)."""
    R = _R()
    sig = []
    for kind, num in (("issue", n), ("pr", pr)):
        rc, out = R.gh(kind, "view", str(num), "--json", "comments")
        if rc != 0: raise OSError(f"gh {kind} view: {(out or '')[:100]}")
        sig.append(len(json.loads(out).get("comments", [])))
    return json.dumps(sig)

def live_tester_snapshot(pr):
    R = _R()
    with R.ghcache.live_prs():
        return R.tester.pr_snapshot(pr, lambda *args: R.gh(*args, timeout=30))


def tester_head_unchanged(reviewed, head):
    """Prove that a live head still carries the reviewed diff after a main update."""
    return bool(reviewed and head and _ask("", "", head, _R().mechsync.pr_diff_unchanged,
                                          own_diff=True, judged_head=reviewed))


def tester_claim(pr, expected="", ttl=5400, clock=None):
    R = _R()
    return R.tester.claim(R.RUNS, R.cur_repo(), pr, lambda: R.live_tester_snapshot(pr), R.tester_result, R._on_head,
                        expected=expected, ttl=ttl, clock=clock or R.time.time, head_unchanged=R.tester_head_unchanged)


def start_cloud_tester(n, pr, level, expected="", start=None):
    """Start an asynchronous tester for the hand command or Codex pass."""
    R = _R()
    cwd, err = R.pr_checkout()                       # #6801: the checkout of the PR's own repo
    if err: return False, f"tester start failed: {err}"
    state, pj, result, token = R.tester_claim(pr, expected)
    if state == "answered": return False, f"already answered ({result['line']})"
    if state == "running": return False, "a tester is already running"
    if state != "go": return False, state
    repo = R.cur_repo()
    started = False
    try:
        T = R.tester_check(pr, R.time.time())
        start = start or R.with_effort(R.remote.start, R.floors("tester", "sonnet")[1], R.floors("tester", "sonnet")[0])
        with R.starts.for_pr(pr):
            s = start(n, R.pr_prefix(n) + T.prompt(n, pr, level, T.preview_url(pr), head=pj["headRefOid"]) + R.TOKEN_NOTE,
                      cwd, name=T.session_name(n), model=R.tester_model(level))
        if not s.get("ok"): return False, f"tester start failed: {s.get('error', '?')}"
        started = True
        message = f"tester started ({level}, PR #{pr}): {s.get('url', '?')}"
        try: R.gh("issue", "comment", str(n), "--body", f"Runner: {message}")
        except Exception as e: R.log_line(f"{R.now()} #{n}: tester start comment failed: {e!r}")
        return True, message
    finally:
        if not started: R.tester.release(R.RUNS, repo, pr, token)


def cloud_test_job(n):
    R = _R()
    try:
        pr = R.find_pr(n)
        if not pr: return False, f"no open PR for #{n}"
        pj = R.live_tester_snapshot(pr)
        if not pj: return False, f"cannot read PR #{pr}"
        level = R.tester.effective_level(R.pr_resume_info(pj)["review"], R.pr_diff(pr))
        return R.start_cloud_tester(n, pr, level if R.tester.needs_test(level) else "T2", pj["headRefOid"])
    except (R.TesterHeld, R.remote.ReadRefused) as e:
        return False, str(e)


def tester_gate(n, review, run_tester, *, existing=None, **options):
    """The merge gate may reuse a test result without starting a tester."""
    R = _R()
    step, level, text = R.fresh_tester().gate(review, run_tester, existing=existing, **options)
    if existing and existing["line"] and (step == "fix" or step == "merge" and R.tester.needs_test(level)):
        R.no_call(n, "tester")
    return step, level, text


def claimed_tester(n, pr, level, start, sleep, clock, timeout_s=5400, poll_s=60, ended=None, expected="", **hooks):
    """Use a recorded result, wait for the existing tester, or hold the claim across both providers and the dead-session retry."""
    R = _R()
    state, pj, result, token = R.tester_claim(pr, expected, 2 * timeout_s + 600, clock)
    if state == "answered":
        R.no_call(n, "tester")
        return result["body"], result["line"]
    if state not in ("go", "running"): return f"tester refused: {state}", ""
    head, repo = pj["headRefOid"], R.cur_repo()
    from provider_run import test as provider_test
    since = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def status():
        snapshot = R.live_tester_snapshot(pr)
        if not snapshot: return {"state": "working"}
        if snapshot["headRefOid"] != head:
            return {"state": "stuck", "body": "PR head moved while waiting for the tester", "line": ""}
        st = R.tester_result(snapshot)
        st["comments"] = [c.get("body", "") for c in R.trust.only(snapshot["comments"]) if c.get("createdAt", "") >= since]
        return st

    if state == "running":
        with _waiting_for_tester(R._tester_file(n)):
            st = R.wait_remote(status, sleep, clock, timeout_s, poll_s, ended)
        if st["state"] == "ended": raise R.Ended("cloud test")
        if st.get("line"): R.no_call(n, "tester")
        return st.get("body") or "running tester posted no TEST line before timeout", st.get("line", "")
    try:
        got = provider_test(R, n, pr, level, head=head)
        if got:
            st = status()
            if st["state"] == "stuck": return st["body"], ""
            return (st["body"], st["line"]) if st["state"] == "done" else got
        return R.remote_tester(n, pr, level, start, status, sleep, clock, timeout_s, poll_s, ended=ended, head=head, **hooks)
    finally:
        R.tester.release(R.RUNS, repo, pr, token)


def remote_tester(n, pr, level, start, get_status, sleep, clock, timeout_s=5400, poll_s=60, ended=None, comment=None, life=None, dead_s=None, nudge=None, nudge_s=None, head=""):
    """#618: the Tester as a cloud session `test-<n>` (Sonnet; Opus for T3) on the PR's preview; its result is a
    `TEST: PASS|FAIL` PR comment (get_status = tester.status of this round). -> (comment, TEST line); '' line = none.
    #1396: a start is logged (run.log) and commented on the issue with the session link; the wait leaves `.runs/<n>/tester_wait` (the no-progress alarm names
    the run); a session that shows no sign of life (life() unchanged for dead_s, one nudge before) is dead: ONE new tester, the second dead = no TEST line."""
    R = _R()
    urls = []
    for attempt in (1, 2):
        if head:
            st = get_status()
            if st["state"] in ("done", "stuck"):
                if st["line"]: R.no_call(n, "tester")
                return st.get("body") or st["line"], st["line"]
        T = R.tester_check(pr, clock())              # #6245: raises TesterHeld while no tester may play a Cloudflare preview
        cwd, err = R.pr_checkout()                   # #6801: the checkout of the PR's own repo
        if err: return f"tester start failed: {err}", ""
        with R.starts.for_pr(pr):                    # #5885: the test starts count on this PR's head
            s = start(n, R.pr_prefix(n) + T.prompt(n, pr, level, T.preview_url(pr), head=head) + R.TOKEN_NOTE, cwd,
                  name=R.tester.session_name(n), model=__import__("provider_run").tester(R, n, R.tester_model(level)))
        if not s.get("ok"): return f"tester start failed: {s.get('error', '?')}", ""
        urls.append(s.get("url", "") or "?")
        R.log_line(f"{R.now()} #{n}: tester ({level}) started for PR #{pr}: {urls[-1]}")
        if comment:
            try: comment(f"Runner: tester started ({level}, PR #{pr}): {urls[-1]}")
            except Exception as e: R.log_line(f"{R.now()} #{n}: tester start comment failed: {e!r}")
        with _waiting_for_tester(R._tester_file(n)):
            st = R.wait_remote(get_status, sleep, clock, timeout_s, poll_s, ended, life, dead_s,
                               (lambda: nudge(s.get("session"))) if nudge and s.get("session") else None, nudge_s)
        if st["state"] == "ended": raise R.Ended("cloud test")
        if st["state"] == "timeout": return f"tester posted no TEST line in {timeout_s // 60} min ({urls[-1]})", ""
        if st["state"] == "dead":
            R.log_line(f"{R.now()} #{n}: tester {urls[-1]} showed no sign of life for {st['minutes']} min")
            if attempt == 2: return f"tester session dead twice, no TEST line ({', '.join(urls)})", ""
            if comment:
                try: comment(f"Runner: the tester session {urls[-1]} showed no sign of life for {st['minutes']} min; starting a new tester (once).")
                except Exception as e: R.log_line(f"{R.now()} #{n}: tester dead comment failed: {e!r}")
            continue
        R.note_tokens(n, "tester", R.token_grace(st, get_status, sleep, clock).get("comments") or [st.get("body") or ""])         # #2051
        if head and st["line"]:
            latest = get_status()
            if latest["state"] in ("done", "stuck"): st = latest
        return st.get("body") or st["line"], st["line"]

