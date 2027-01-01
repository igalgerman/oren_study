"""#5504: the reads of the start checks of one runner pass: the PR look-up (once per issue in the filler, #5527) and the seconds each kind of read took,
kept for the pass log. New code beside runner.py (#4912); runner's names are read through _R() at call time."""
import contextlib, json, sys, threading
from time import monotonic as _clock

def _R(): return sys.modules["runner"]

__all__ = ['reads_start', 'read_timed', 'reads_summary', 'log_reads', 'lookups_once', 'resume_lookup_safe', 'resume_lookup']

_L, _LOCK = threading.local(), threading.Lock()

def reads_start():
    """A new pass on this thread: count from zero."""
    _L.spent = {}

@contextlib.contextmanager
def read_timed(kind):
    """Add the seconds inside to `kind` of this pass (nothing outside a pass)."""
    spent, t0 = getattr(_L, "spent", None), _clock()
    try: yield
    finally:
        if spent is not None:
            with _LOCK: spent[kind] = spent.get(kind, 0.0) + _clock() - t0

def reads_summary():
    """'PR 41 s, session 12 s, ..., read ahead 15 s' ('' = nothing was read). Reads made side by side add up in their kind: 'read ahead' is the clock time."""
    spent = getattr(_L, "spent", None) or {}
    return ", ".join(f"{k} {v:.1f} s" for k, v in sorted(spent.items(), key=lambda kv: (kv[0] == "read ahead", -kv[1])))

def log_reads():
    """One pass log line: the seconds per kind of read."""
    text = reads_summary()
    if text: _R().log_line(f"{_R().now()} pass start-check reads: {text}")

def resume_lookup_safe(n):
    """#2185: auto_resume's lookup: a refused read ends the lookups of this pass (one log line), the issue stays blocked as it was."""
    R = _R()
    if "resume" in R.SKIPPED: return None
    try: return R.resume_lookup(n)
    except R.remote.ReadRefused as e: R.skip_step("resume", e); return None

@contextlib.contextmanager
def lookups_once():
    """#5527: inside, resume_lookup reads each issue once (the filler: several start checks ask about the same PR)."""
    _L.memo = {}
    try: yield
    finally: _L.memo = None

def resume_lookup(n):
    """#264: pr_resume_info of issue n's open PR (lane/<n> or claude/*, #249 helper), or None."""
    memo = getattr(_L, "memo", None)
    if memo is None: return _lookup(n)
    if n not in memo: memo[n] = _lookup(n)
    return memo[n]

@read_timed("PR")
def _lookup(n):
    R = _R()
    pr = R.find_pr(n)
    if not pr: return None
    rc, out = R.gh("pr", "view", str(pr), "--json", "number,state,isDraft,mergeable,headRefOid,commits,comments,headRefName,baseRefName,statusCheckRollup,labels")    # #3492: statusCheckRollup: a held head whose checks turned red
    if rc: raise R.remote.ReadRefused("GitHub read refused: %s" % (out or "no answer").strip()[:200])      # #5857: the PR is there but unread: not a PR without a number, and not 'no open PR'
    try: pj = json.loads(out)
    except ValueError: raise R.remote.ReadRefused(f"unreadable answer for PR #{pr}")
    return R.resume_info(n, pj)
