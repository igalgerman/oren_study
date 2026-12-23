"""What a PR's comments say about its current head (pr_resume_info), and the review PASS and tester PASS that a main-only merge keeps (#5149). runner.py re-exports every name
here (`from runner_resume import *`); names of runner are read through _R() at call time (test_runner_split.py checks it). Tests: test_5149_test_carry.py."""
import sys
from datetime import datetime, timezone

def _R(): return sys.modules["runner"]

__all__ = ['pr_resume_info', 'carried_test', 'carried_verdict']

_CARRIED = set()      # (current head, VERDICT or TEST comment time) pairs proved main-only; only a yes is kept (a failed read is tried again)
_FETCHED = {}         # checkout -> time.monotonic() of the last fetch of main here (#5284)
MAIN_FRESH_S = 60

def _head_carries(body, created, new):
    """True when head `new` is the head the VERDICT / TEST comment (`body`, made at `created`) judged plus merges of main only, by the test the review and the owner's
    yes are carried by (mechsync.pr_diff_unchanged). The judged head comes from git (the cached PR list has no commit ids): the newest commit of the branch's
    own line that the comment belongs to (_on_head). Reads in the PR's checkout (mech_root; a shallow one, as in merge.yml, is completed first).
    Anything unreadable = False (a new review / test). Never raises.
    #5284: main is fetched at most once per MAIN_FRESH_S and a commit that is here is never fetched again. An older main can only say False, never a
    wrong True; the merge step fetches main itself."""
    if (new, created) in _CARRIED: return True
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
        same = bool(old) and old != new and R.mechsync.pr_diff_unchanged(git, old, new, main)
    except Exception: return False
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
    """(VERDICT line, comment body) of the review PASS / PASS-NOTES of an older head that the current head keeps (only main was merged since), else ('', '').
    Only the NEWEST trusted VERDICT counts: a later FIX or PURPLE is never skipped. A pre-check bounce is no review (precheck.is_bounce) and is passed over."""
    R = _R()
    for c in reversed(R.trust.only(pj.get("comments") or [])):
        line, body = R.remote.verdict_from([c.get("body", "")])
        if not line or R.precheck.is_bounce(line): continue
        new = pj.get("headRefOid", "")
        ok = R.parse_verdict(line)[0] in ("pass", "notes") and bool(new) and _head_carries(body, c.get("createdAt", ""), new)
        return (line, body) if ok else ("", "")
    return "", ""

def pr_resume_info(pj):
    """Pure but for the two carries: `gh pr view --json number,mergeable,headRefOid,commits,comments` -> {pr, mergeable, verdict, sha, review, test}.
    review = the body of the head's VERDICT comment (its TEST level line, #618); test = the head's last `TEST: PASS|FAIL` line. #5149: a head with no
    VERDICT / TEST line of its own keeps the older head's PASS when only main was merged since."""
    R = _R()
    head = max((c.get("committedDate", "") for c in pj.get("commits") or []), default="")
    since = [c.get("body", "") for c in R.trust.only(pj.get("comments") or []) if R._on_head(c.get("body", ""), c.get("createdAt", ""), head, pj.get("headRefOid", ""))]
    line, body = R.remote.verdict_from(since)
    if not line or R.precheck.is_bounce(line):      # #5149: a bounce started no review: a carried PASS beats it, else it stands
        kept = carried_verdict(pj)
        if kept[0]: line, body = kept
    return {"pr": pj.get("number"), "mergeable": pj.get("mergeable", ""), "verdict": line,
            "sha": pj.get("headRefOid", ""), "review": body, "test": R.tester.result_from(since)[0] or carried_test(pj), **({"base": pj["baseRefName"]} if pj.get("baseRefName") else {}),
            "ci_red": R.merge_rules.red_checks(R.gate_checks(pj.get("statusCheckRollup"), R.cur_repo()))}      # #3492: the GATING checks of the head that failed ([] when the rollup was not asked for); #4009: gate_checks as held_red, a red non-gating check is not due
