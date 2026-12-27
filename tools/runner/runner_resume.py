"""Resumes of an open PR (auto_resume, orphan_resumes), what its comments say about its current head (pr_resume_info), the one claim before a review start (review_start, #5578), and the review PASS and tester PASS that a main-only merge keeps (#5149). runner.py re-exports every name
here (`from runner_resume import *`); names of runner are read through _R() at call time (test_runner_split.py checks it). Tests: test_5149_test_carry.py."""
import json, sys
from datetime import datetime, timezone

def _R(): return sys.modules["runner"]

__all__ = ['pr_resume_info', 'carried_test', 'carried_verdict', 'auto_resume', 'orphan_resumes', 'ORPHAN_GRACE_S', 'MAX_ORPHAN_RESUMES', 'review_start', 'fix_resume']

_CARRIED = set()      # (current head, VERDICT or TEST comment time) pairs proved main-only; only a yes is kept (a failed read is tried again)
_FETCHED = {}         # checkout -> time.monotonic() of the last fetch of main here (#5284)
MAIN_FRESH_S = 60

def review_start(n, pr, sha, who, local=False):
    """#5578: every review start takes ONE claim keyed by PR and diff first -> ('go' | 'held' | 'pass', key) (review_claim.take). The diff is used only while
    the PR head is still `sha` (else the claim is keyed by `sha`, so a PASS of an older head never covers a diff it did not see). Never raises."""
    R = _R()
    try:
        diff = R.pr_diff(pr)
        if diff and R.head_oid_live(pr) != sha: diff = ""
    except Exception: diff = ""
    return __import__("review_claim").take(R.RUNS, pr, sha, diff, who, local=local)

def fix_resume(red0, info, pr=0):
    """#1467: a resume at 'fix' re-reads the PR's own VERDICT for the head. PASS / PASS-NOTES -> ('merge', that verdict, BLUE notes text to
    post once); a fix with no FIX or TEST: FAIL line to work from -> ('review', '', ''); else ('fix', the red text, '').
    #6217: a pre-check bounce is no review and its text may be out of date (a corrected PR body moves no head) -> 'review': the loop runs the pre-check first,
    on the PR as it is now, and starts a fix round with the fresh text only when it still fails. The cached `info` may miss a newer PASS of the head (#5892), so
    GitHub itself is asked first (head_pass of `pr`): a PASS there -> 'merge', and info["sha"] becomes the head it was read from."""
    R = _R()
    v = (info or {}).get("verdict", "")
    kind, text, _ = R.parse_verdict(v)
    if kind in ("pass", "notes"): return "merge", v, (text if kind == "notes" else "")
    if R.precheck.is_bounce(v or red0):
        live = R.head_pass(pr) if pr else None
        if not live: return "review", "", ""
        info["sha"], kind, text = live[0], *R.parse_verdict(R.remote.verdict_from([live[1]])[0])[:2]
        return "merge", live[1], (text if kind == "notes" else "")
    if kind == "fix" and R.has_points(v): return "fix", v, ""           # #2618: a FIX with no point is no fix round: the review starts
    if (R.parse_verdict(red0)[0] == "fix" and R.has_points(red0)) or R.tester.parse_result((red0 or "").splitlines()[0] if red0 else "")[0] == "fail": return "fix", red0, ""
    return "review", "", ""

def _ask(body, created, new, test):
    """test(git, judged head, new, main) -> bool, asked for the head the VERDICT / TEST comment (`body`, made at `created`) judged. The judged head comes from git (the
    cached PR list has no commit ids): the newest commit of the branch's own line that the comment belongs to (_on_head). Reads in the PR's checkout (mech_root; a
    shallow one, as in the sweep of merge.yml, is completed first). No older head or anything unreadable = False (a new review / test). Never raises.
    #5284: main is fetched at most once per MAIN_FRESH_S and a commit that is here is never fetched again. An older main can only say False, never a
    wrong True; the merge step fetches main itself."""
    try:
        R = _R()
        root, err = R.mech_root()
        if err: return False
        main = f"{R.REMOTE}/{R.BRANCH}"
        git = lambda a: R.run(["git", *a], cwd=str(root))[:2]
        if git(["rev-parse", "--is-shallow-repository"])[1].strip() == "true": git(["fetch", "-q", "--unshallow", R.REMOTE])
        want = [] if R.time.monotonic() - _FETCHED.get(str(root), -MAIN_FRESH_S) < MAIN_FRESH_S else [R.BRANCH]
        if want: _FETCHED[str(root)] = R.time.monotonic()
        if git(["cat-file", "-e", new + "^{commit}"])[0]: want.append(new)
        if want: git(["fetch", "-q", R.REMOTE, *want])
        rc, out = git(["log", "--first-parent", "--format=%H %ct", new, f"^{main}"])
        rows = [] if rc else [r.split() for r in out.split("\n") if r.strip()]
        old = next((h for h, t in rows if R._on_head(body, created, datetime.fromtimestamp(int(t), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), h)), "")
        return bool(old) and old != new and bool(test(git, old, new, main))
    except Exception: return False

def _head_carries(body, created, new):
    """True when head `new` is the head the comment judged plus merges of main only, by the test the review and the owner's yes are carried by
    (mechsync.pr_diff_unchanged)."""
    if (new, created) in _CARRIED: return True
    same = _ask(body, created, new, _R().mechsync.pr_diff_unchanged)
    if same: _CARRIED.add((new, created))
    return same

def carried_test(pj):
    """The `TEST: PASS` line of an older head of the PR that the current head keeps (only main was merged since), else ''. Only the NEWEST trusted TEST result
    counts: a later FAIL is never skipped."""
    R = _R()
    for c in reversed(R.trust.only(pj.get("comments") or [])):
        line = R.tester.result_from([c.get("body", "")])[0]
        if not line: continue
        new = pj.get("headRefOid", "")
        ok = R.tester.parse_result(line)[0] == "pass" and bool(new) and _head_carries(c.get("body", ""), c.get("createdAt", ""), new)
        return line if ok else ""
    return ""

def carried_verdict(pj):
    """(VERDICT line, comment body) of the review PASS / PASS-NOTES of an older head that the current head keeps (only main was merged since, or #5719 only the runner's
    scripts changed it), else ('', ''). Only the NEWEST trusted VERDICT counts: a later FIX or PURPLE is never skipped, except a FIX whose points a script did
    completely (script_heads.fix_done). A pre-check bounce is no review (precheck.is_bounce) and is passed over."""
    R = _R(); SH = __import__("script_heads")
    keeps = lambda git, old, new, main: SH.keeps(git, pj.get("number") or 0, old, new, main, R.RUNS)
    fixed = lambda git, old, new, main: SH.fix_done(git, old, new, main, R.RUNS)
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
    review = the body of the head's VERDICT comment (its TEST level line, #618); test = the head's last `TEST: PASS|FAIL` line. #5149: a head with no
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
            "sha": pj.get("headRefOid", ""), "review": body, "test": R.tester.result_from(since)[0] or carried_test(pj), **({"base": pj["baseRefName"]} if pj.get("baseRefName") else {}),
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
    out = []
    for i in issues:
        n, L = i["number"], i["labels"]
        if "blocked" not in L or {"ready-for-human", "in-progress", "auto-wait"} & set(L): continue   # #5830: auto-wait is auto_wait.py's own mark, it lifts it
        cap = R.run_cap.limit_hold(n)                                # #5279: a limit's own hold (run cap, parked for good, day limit) may be left for a PR step
        if R.NL.no_lane(L) and not cap: continue                     # a hand manual hold is never resumed
        info = lookup(n)
        if not info or not info.get("pr"): continue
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
                tell(f"#{n} still blocked after {k} auto-resumes (PR #{info['pr']}, next step {step}) - decide: fix by hand, split or close")
            continue
        if cap: R.run_cap.out_for_rereview(n, info.get("sha", ""))   # #3699: the watchdog must not read the labels going as the planner's release
        hold = ["blocked", "needs-orchestrator"] + (sorted(R.NL.NO_LANE) + ["parked-final"] if cap else [])
        R.set_resume(n, step, red, info.get("sha", ""))
        R._resume_file(n, "resumes").write_text(str(k + 1))
        set_labels(n, add=["ready-for-agent"], remove=hold)
        comment(n, f"Runner (#5279): out of the limit hold for the {step} step of PR #{info['pr']} (head {info.get('sha', '')[:7]})." if cap
                   else f"Runner: auto-resume {k + 1}/{R.AUTO_RESUMES} at {step} (PR #{info['pr']} is open).")
        i["labels"] = [l for l in L if l not in hold] + ([] if "ready-for-agent" in L else ["ready-for-agent"])
        out.append((n, step))
    return out

# #1209: after a PC reboot a cloud run that died mid-flight stays in-progress with no run behind it (the lanes poller only takes ready issues).
ORPHAN_GRACE_S = 300         # an issue must look runless for this long before it is picked up (a run between two steps is not an orphan)
MAX_ORPHAN_RESUMES = 3

def orphan_resumes(issues, live, lookup, queue, log, seen, now, locked=None, where=None, tell=None, grace=ORPHAN_GRACE_S):
    """#1209, each watchdog tick: OPEN issues labelled in-progress (cloud, not manual) with NO live run (not in `live` = the poller's lanes and run-<n> windows,
    no issue lock) whose lane PR is open and not a draft -> store the right step (review / fix / resolve / merge, same rule as #264) and hand the issue to the lanes
    poller (queue(issue)): no new worker, no new label, and it goes before any new work. Only after `grace` s of being seen runless (seen = {str(n): first time}, kept
    by the caller), at most MAX_ORPHAN_RESUMES per issue, then it stays with the orchestrator (told once). Every pickup is one log line. -> [(n, step)]"""
    R = _R()
    locked, where = locked or (lambda n: False), where or R.where_of
    out, now_orph = [], set()
    for i in issues:
        n, L = i["number"], i["labels"]
        if "in-progress" not in L or R.NL.no_lane(L) or n in live or locked(n) or where(n) != "remote": continue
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
        if k >= MAX_ORPHAN_RESUMES:
            if not R._resume_file(n, "orphan_capped").exists():
                R._resume_file(n, "orphan_capped").write_text("1")
                if tell: tell(f"#{n} in-progress with no live run and an open PR #{info['pr']}, already picked up {k} times: decide (fix by hand, split or close)")
            continue
        R.set_resume(n, step, red, info.get("sha", ""))
        R._resume_file(n, "orphans").write_text(str(k + 1))
        queue({kk: i[kk] for kk in ("number", "labels", "title", "createdAt") if kk in i})
        seen.pop(str(n), None)
        log(f"#{n}: in-progress with no live run, PR #{info['pr']} open -> resumed at {step} ({k + 1}/{MAX_ORPHAN_RESUMES}, #1209)")
        out.append((n, step))
    for k in [k for k in seen if k not in now_orph and k not in {str(n) for n, _ in out}]: seen.pop(k, None)    # not runless any more: forget it
    return out
