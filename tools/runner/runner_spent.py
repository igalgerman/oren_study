"""Start checks of a spent GitHub read budget (#4707, #5047), split from runner.py (#4912): spent_fresh, local_refuse, live_elsewhere, cache_fresh;
their time limit in one runner pass (#2294): time_limit, timed_lookup;
the picks that limit left unread (load_unread, save_unread) and the kept answer of a held pick (held_cached, held_stamp).
runner.py re-exports every name here (`from runner_spent import *`). Runner's names are read through _R() at call time, so a fake set on runner
reaches this code (test_runner_split.py checks it)."""
import contextlib, json, sys
from time import monotonic as _clock      # tests swap in a fake clock
_wall = lambda: _R().time.time()      # tests swap in a fake; the stamp in a hold file outlives the process

def _R(): return sys.modules["runner"]

__all__ = ['spent_fresh', 'local_refuse', 'live_elsewhere', 'cache_fresh', 'time_limit', 'timed_lookup', 'load_unread', 'save_unread', 'held_cached', 'held_stamp', 'held_refuse', 'checked_once']

START_CHECK_S = 150        # #2294: per step (start checks, resume look-ups) of one pass; both together stay well under pass_lock_max_min (10 min), where the watchdog ends the pass with nothing started

def time_limit(step, seconds=None):
    """#2294: -> up() for one step of one pass: True when its checks have used `seconds`. The checks ran one after another with no limit and the picks start only after
    all of them, so a slow GitHub left the lanes empty for many minutes. Asked BEFORE a check, never inside one (a cut read could look like 'free'). One log line.
    #5417: run each check inside `with up.spending():`: only that time counts. It was wall time since the first check, so the look-ups and starts between two checks
    used the limit up and the refill of a dropped pick's lane checked nothing."""
    s, spent = START_CHECK_S if seconds is None else seconds, [0.0]
    def up():
        if spent[0] < s: return False
        if step not in _R().TIMED:
            _R().TIMED.append(step)
            if step not in _R().SKIPPED: _R().SKIPPED.append(step)
            _R().log_line(f"{_R().now()} pass step {step}: time limit ({s} s) reached, the rest is not read this pass (#2294)")
        return True
    @contextlib.contextmanager
    def spending():
        t0 = _clock()
        try: yield
        finally: spent[0] += _clock() - t0
    up.spending = spending
    return up

def timed_lookup(step, look):
    """#2294: a look-up that answers None (unknown: the issue stays as it is, as for a refused read) once the step's time limit is reached."""
    up = time_limit(step)
    def f(n):
        if up(): return None
        with up.spending(): return look(n)
    return f

HELD_CACHE_S = 600         # #2294: how long "held for the owner's merge-OK" is kept; accepted cost: an OK can be seen this much late

def _unread_file(): return _R().RUNS / "unread_picks.json"

def load_unread():
    """#2294: the picks an earlier pass left unread (time limit or spent read budget), the longest waiting first. pass_choice checks them first."""
    try: return [int(n) for n in json.loads(_unread_file().read_text(encoding="utf-8"))]
    except (OSError, ValueError, TypeError): return []

def save_unread(check, refused):
    """#2294: keep this pass's unread picks for the next one (check = the pass's refuse_safe, refused = REFUSED). A pass that checked nothing keeps the list."""
    if not getattr(check, "ran", False): return
    left = [n for n, why in refused.items() if why in ("budget-spent", "time-limit")]
    old = [n for n in load_unread() if n in left]
    try:
        _R().RUNS.mkdir(parents=True, exist_ok=True)
        _unread_file().write_text(json.dumps(old + [n for n in left if n not in old]), encoding="utf-8")
    except OSError: pass

def held_cached(n):
    """#2294: True = issue n was found held for the OWNER's merge-OK less than HELD_CACHE_S ago and the gh cache shows that PR open on the same head with no red
    check: no live read. An approver (model) wait is never kept: local files release it. Anything unknown -> False (read live)."""
    try:
        h = json.loads(_R()._resume_file(n, "merge_ok_hold").read_text(encoding="utf-8"))
        if h.get("model") or not 0 <= _wall() - h["checked"] < HELD_CACHE_S: return False
        c = _R().ghcache._usable(_R().time.time())
        p = next(p for sec in (c, c.get("game") or {}) for p in sec.get("prs") or [] if p.get("number") == h["pr"] and p.get("headRefOid") == h["sha"])
        red = any(str(x.get(k)).upper() in ("FAILURE", "ERROR") for x in p.get("statusCheckRollup") or [] for k in ("state", "conclusion"))
        return p.get("state", "OPEN") == "OPEN" and not red
    except Exception: return False

def held_stamp(n):
    """#2294: note on the hold record when the live check last said 'still held'."""
    f = _R()._resume_file(n, "merge_ok_hold")
    try: f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "checked": _wall()}), encoding="utf-8")
    except (OSError, ValueError, TypeError): pass

def held_refuse(gate=None, lookup=None):
    """#1355: pass_choice refusal for an issue whose head is held for the owner's merge-OK: it takes no lane slot (the next ready issue starts).
    #2294: the answer is kept for HELD_CACHE_S (held_cached), so the same held picks do not use every pass's time."""
    def f(n):
        if not _R()._resume_file(n, "merge_ok_hold").exists(): return False
        if held_cached(n): return True
        held = _R().held_merge_ok(n, (lookup or _R().resume_lookup)(n), gate)
        if held: held_stamp(n)
        return held
    return f

def checked_once(check, ready):
    """#3739: a pass_choice refusal asked at most once per issue and pass (the checks read GitHub). #2294: before the first pick is checked, the ones the last
    pass left unread (check.first, still ready()) are checked, so the same first picks do not use the time of every pass."""
    asked, first = {}, list(getattr(check, "first", ()))
    def ask(n):
        if n not in asked: asked[n] = check(n)
        return asked[n]
    def f(n):
        if first:
            ok = ready()
            for m in first:
                if m in ok: ask(m)
            first.clear()
        return ask(n)
    return f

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
        why = "" if _R().doublework.red_p0((me or {}).get("labels")) else _R().doublework.overlap_why(n, (me or {}).get("body") or "", [(i["number"], i.get("body") or "") for i in issues if "in-progress" in (i.get("labels") or [])])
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
        if any(_R()._resume_file(n, k).exists() for k in ("resume", "merge_ok_hold", "tests_hold")) or _R().pending_answer(n): return False
        c = _R().ghcache._usable(_R().time.time() if now is None else now)
        if not c or {str(n), f"g:{n}", "*", "?", "new", "g:new", "@pr", "g:@pr"} & _R().ghcache._dirty_since(c["ts"]): return False      # a PR created since the read
        for repo, sec in [(_R().REPO, c)] + ([(_R().remote.repos.GAME, c["game"])] if c.get("game") and _R().remote.repos.GAME else []):
            prs = sec.get("prs") or []
            if not (sec.get("prs_complete") or sum(p.get("state") == "OPEN" for p in prs) >= sec.get("open_prs", 0)): return False
            if not sec.get("lanes_complete") or any(b == str(n) or b.startswith(f"{n}-") for b in (sec.get("lanes") or {})): return False      # lane/<n>, lane/<n>-<k>, lane/<n>-redo
            if any(p.get("state", "OPEN") == "OPEN" and _R().remote.belongs(n, p.get("headRefName"), p.get("body"), repo) for p in prs): return False
        return True
    except Exception: return False
