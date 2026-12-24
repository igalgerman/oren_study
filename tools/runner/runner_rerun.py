"""#5487: the one re-run of the Opus approver after the owner turns the self-managed rules on (moved out of runner.py, #4912)."""
import sys

__all__ = ["_approver_rerun", "skip_stat"]

def _R():
    """The runner module that imported this one (tests patch names on it)."""
    return sys.modules["runner"]

def skip_stat(n, lane, why, **extra):
    """#4444: ONE `review_skip` stat event (cause = same-head | main-merge) for every review the cut skipped, so the report can count them next to the send-back rate; a skip is no verdict
    (no review_pass / review_fix). Never raises."""
    try: _R().stat(n, lane, "review_skip", cause=why, **extra)
    except Exception: pass

_RERUN_SEEN = set()      # (pr, head) already looked at: the file list is read once per head

def _approver_rerun(pr, head, issues, labels=(), log=None):
    """#5487: the ONE supported re-run after the owner turns the self-managed rules on: the approver records of this PR's issue made before the switch (an OWNER-ONLY
    REJECT, the empty 'stays with the owner' marker, a carried REJECT) are set aside (renamed before5487_*, never deleted), only for a PR that is now of an
    instruction-wording kind. The next pass then starts the approver again and the owner card is retired (merge_ok.approver_working). Never raises."""
    import approver, owner_auto
    try:
        at = owner_auto.turned_on_at()
        if not at or (pr, head) in _RERUN_SEEN: return False
        old = [f for f in _R()._approver_mark(pr, head, issues).parent.glob("approver_*") if f.stat().st_mtime < at]
        if not old: return False
        files, pt = _R()._approver_files(pr, log)
        if files is None: return False      # unreadable: looked at again next pass
        _RERUN_SEEN.add((pr, head))
        if not approver.SWITCH_KINDS & set(approver.approver_kinds(files, labels, pt)): return False
        for f in old: f.replace(f.with_name("before5487_" + f.name))
        msg = f"#5487: PR #{pr} head {head[:7]}: judged before the self-managed rules: the Opus approver looks at it again"
        _R().log_to(log, "[runner] " + msg) if log else _R().log_line(msg)
        return True
    except Exception: return False
