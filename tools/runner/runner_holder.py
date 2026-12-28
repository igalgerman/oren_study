"""Does this machine hold the control block (#5323, placement.py)? The question before a pass and before every merge, split from runner.py (it may not grow, #5450).
runner.py re-exports every name here (`from runner_holder import *`). Runner's names are read through _R() at call time, so a fake set on runner
reaches this code (test_runner_split.py checks it). merge_block asks it first (merge.py, #5713)."""
import sys
import placement

def _R(): return sys.modules["runner"]

__all__ = ['not_here']

def not_here():
    """'' = this machine holds the control block (passes and merges), else why not."""
    return placement.refused(_R().RUNS)
