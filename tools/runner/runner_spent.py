"""Start checks of a spent GitHub read budget (#4707, #5047), split from runner.py (#4912): spent_fresh, local_refuse, live_elsewhere, cache_fresh.
runner.py re-exports every name here (`from runner_spent import *`). Runner's names are read through _R() at call time, so a fake set on runner
reaches this code (test_runner_split.py checks it)."""
import sys

def _R(): return sys.modules["runner"]

__all__ = ['spent_fresh', 'local_refuse', 'live_elsewhere', 'cache_fresh']

def spent_fresh(n, fresh=None, local=None):
    """#4707: the one rule for a start check whose GitHub read was refused (spent budget), at all three call sites (start-checks, open-pr, fresh-work):
    -> (True, '') start: the gh cache proves n fresh (fresh(n)) AND the read-free local checks (local(n) -> reason code or '') pass;
    (False, reason) a local check refuses it; (False, '') unknown (not cache-fresh): not started this pass (#4643). Only the GitHub reads are skipped."""
    try:
        if not (fresh and fresh(n)): return False, ""
        why = local(n) if local else ""
    except Exception: return False, ""
    return (False, why) if why else (True, "")

def local_refuse(n, issues=(), hh=None, lg=None):
    """#4707: the start checks that need no GitHub read, run when a spent budget skips the reads: the start gate (HH.refuse, #4344 hold or script close),
    the Acceptance quality gate (lg, #4324), the issue lock held by another runner process (a live session, #843), the same-file rule (overlap_probe,
    #2881) answered from the pass's own issue list (bodies and labels, no read) and live_elsewhere (#5047: claude/* branch,
    live cloud session). -> REFUSED reason code, '' = free. hh/lg errors count as a refusal here:
    on a spent budget nothing else can say the issue is free."""
    def safe(f):
        try: return bool(f and f(n))
        except Exception: return True
    if safe(hh): return "start-gate"
    if safe(lg): return "acceptance-quality"
    if safe(lambda k: _R().FileLock(f"issue-{k}").held_by_other()): return "stale-session"
    try:
        me = next((i for i in issues if i.get("number") == n), None)
        why = _R().doublework.overlap_why(n, (me or {}).get("body") or "", [(i["number"], i.get("body") or "") for i in issues if "in-progress" in (i.get("labels") or [])])
    except Exception: why = "overlap unknown"
    if why.startswith("#"): return "same-file"      # #5047
    if why or me is None: return "stale-session"
    if live_elsewhere(n): return "stale-session"
    return ""

def live_elsewhere(n, now=None):
    """#5047: the part of fresh_probe (#843) that needs no GitHub read and cache_fresh cannot see: a fresh claude/github-issue-<n>-* branch (git only)
    or a live cloud session in the gh cache's comments of n. Anything unreadable or cut -> True (unknown is not free)."""
    try:
        now = _R().time.time() if now is None else now
        if _R().doublework.fresh_branch(_R().remote.branch_dates(n, _R().run), n, now, _R().remote._epoch): return True
        i = next(i for i in _R().ghcache._usable(now)["open"] if i["number"] == n)
        cs = i.get("comments") or []
        if i.get("comments_cut") and not any((c.get("body") or "").startswith(_R().remote.STARTED) for c in cs): return True
        return _R().doublework.live_session(cs, now, _R().remote.current_run, _R().remote.state_from, _R().remote._epoch)
    except Exception: return True

def cache_fresh(n, now=None):
    """#4707: True when issue n is provably fresh without a live read: the gh cache is usable (not older than MAX_AGE), complete for open PRs and lane
    branches, has no open PR of n (lane/<n> head or a Fixes line) and no lane/<n> branch in any repo, no write to n since it was read, and n has no local
    resume step, merge-OK hold or pending owner answer. Anything unknown -> False (a spent budget still refuses it, #4643)."""
    try:
        if any(_R()._resume_file(n, k).exists() for k in ("resume", "merge_ok_hold")) or _R().pending_answer(n): return False
        c = _R().ghcache._usable(_R().time.time() if now is None else now)
        if not c or {str(n), f"g:{n}", "*", "?", "new", "g:new", "@pr", "g:@pr"} & _R().ghcache._dirty_since(c["ts"]): return False      # a PR created since the read
        for repo, sec in [(_R().REPO, c)] + ([(_R().remote.repos.GAME, c["game"])] if c.get("game") and _R().remote.repos.GAME else []):
            prs = sec.get("prs") or []
            if not (sec.get("prs_complete") or sum(p.get("state") == "OPEN" for p in prs) >= sec.get("open_prs", 0)): return False
            if not sec.get("lanes_complete") or any(b == str(n) or b.startswith(f"{n}-") for b in (sec.get("lanes") or {})): return False      # lane/<n>, lane/<n>-<k>, lane/<n>-redo
            if any(p.get("state", "OPEN") == "OPEN" and _R().remote.belongs(n, p.get("headRefName"), p.get("body"), repo) for p in prs): return False
        return True
    except Exception: return False
