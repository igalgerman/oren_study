"""#5504: the start checks of one runner pass. The reads of the next few ready picks are made side by side, ahead of their check (which then finds them in
the pass memo, #5417), and the seconds each kind of read took are kept for the pass log. New code beside runner.py (#4912); runner's names are read through
_R() at call time."""
import contextlib, json, sys, threading
from concurrent.futures import ThreadPoolExecutor
from time import monotonic as _clock

def _R(): return sys.modules["runner"]

__all__ = ['reads_start', 'read_timed', 'reads_summary', 'log_reads', 'read_ahead', 'resume_lookup_safe', 'resume_lookup']

AHEAD = 6                       # picks read side by side; a pass that accepts its first picks reads at most AHEAD - 1 it did not need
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

@read_timed("PR")
def resume_lookup(n):
    """#264: pr_resume_info of issue n's open PR (lane/<n> or claude/*, #249 helper), or None."""
    R = _R()
    pr = R.find_pr(n)
    if not pr: return None
    rc, out = R.gh("pr", "view", str(pr), "--json", "number,state,isDraft,mergeable,headRefOid,commits,comments,headRefName,baseRefName,statusCheckRollup")    # #3492: statusCheckRollup: a held head whose checks turned red
    try: pj = json.loads(out) if rc == 0 else {}
    except ValueError: return None
    return R.resume_info(n, pj)

def _order(issues):
    """The ready issue numbers, first to be checked first: the last pass's unread ones (#2294), then pick order."""
    R = _R()
    return R.load_unread() + [i["number"] for i in sorted(R.ready_issues(issues, R.pending_nums(issues)), key=R.order_key(issues))]

def _warm(n, spent):
    """The reads of issue n's start check, no decision and no write. A failed read is left to the check itself."""
    R = _R()
    _L.spent = spent
    def quietly(f):
        try: f()
        except Exception: pass      # also ReadRefused: the check asks again and handles it
    with R.ghcache.pass_thread():
        if not (R._resume_file(n, "resume").exists() or R.pending_answer(n)):
            quietly(lambda: R.resume_lookup(n))
            def session():
                with read_timed("session"): R.remote.live_session(n, R.run)
            quietly(session)
            def same_file():
                with read_timed("same file"): R.overlap_probe(n)
            quietly(same_file)

def read_ahead(issues):
    """issues = the pass's open issues. -> ahead(n), called before n is checked: reads n and the next unread ones side by side."""
    left = list(dict.fromkeys(_order(issues)))
    done = set()
    def ahead(n):
        if n in done or not _R().ghcache.memo_on(): return      # no memo = the check would read again
        first = not done
        batch = [n, *[m for m in left if m != n and m not in done][:AHEAD - 1]]
        done.update(batch)
        spent = getattr(_L, "spent", None)
        with read_timed("read ahead"):
            if first:                                       # the lists every check shares are read once, before the threads start
                _warm(batch.pop(0), spent)
            if batch:
                with ThreadPoolExecutor(max_workers=len(batch)) as ex: list(ex.map(lambda m: _warm(m, spent), batch))
    return ahead
