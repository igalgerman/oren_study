"""Does this machine hold the control block (#5323, placement.py)? The question before a pass and before every merge, split from runner.py (it may not grow, #5450).
runner.py re-exports every name here (`from runner_holder import *`). Runner's names are read through _R() at call time, so a fake set on runner
reaches this code (test_runner_split.py checks it)."""
import sys
import placement

def _R(): return sys.modules["runner"]

__all__ = ['not_here', 'merge_block', 'unreadable_gate']

def not_here():
    """'' = this machine holds the control block (passes and merges), else why not."""
    return placement.refused(_R().RUNS)

def merge_block(pr, log=None, repo=None, sha="", no_log=False):
    if why := _R().not_here(): return why      # like an unreadable gate: wait, never BLOCKED
    with _R().ghcache.merge_reads(): return _R()._merge_block(pr, log, repo, sha, no_log)     # #1610: slow mode never holds the guard's reads

def unreadable_gate(why):
    """Pure (#908): True when merge_block's refusal only means 'the gate could not be read' (never a reason to BLOCK)."""
    return why.startswith(("cannot read the owner gate", "cannot read PR", "cannot read the PR", placement.REFUSED))   # #932: also the PR labels/body/commits reads (rate limit or timeout)
