"""#3274: the open-PR list read that GitHub refuses as too large (GraphQL node limit 500,000: comments + commits + files + checks of 100 PRs).
read(gh, fields) asks for the full list first; a refusal is retried ONCE on the small form (list: light fields only; then one `gh pr view` per PR
for the heavy ones, which go over REST, #2274). Still failing = None (unreadable), NEVER [] (no PRs). After a refusal the small form is used
directly for SMALL_FOR_S seconds, so a tick does not pay a refused call first. Callers: mergegap, automerge_check, conflicts, name_redo, watchdog (red_stale)."""
from __future__ import annotations
import collections, contextlib, json, re, threading, time
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from shapes import PullRequest

HEAVY = ("comments", "commits", "files", "statusCheckRollup")      # connections that carry author / check nodes
SMALL_FOR_S = 1800
_small = {"until": 0.0}

def _load(out) -> list[PullRequest] | None:
    try: d = json.loads(out)
    except (ValueError, TypeError): return None
    return d if isinstance(d, list) else None

TOO_LARGE = re.compile(r"node limit|500,?000|too large|exceeds", re.I)

def _list(gh, fields, limit, repo="") -> tuple[list[PullRequest] | None, bool]:
    """-> (list or None, refused-as-too-large)"""
    rc, out = gh("pr", "list", *(["--repo", repo] if repo else []), "--state", "open", "--limit", str(limit), "--json", ",".join(fields))
    return (None, bool(TOO_LARGE.search(out or ""))) if rc else (_load(out), False)

SIGN = ("updatedAt", "headRefOid", "mergeStateStatus")      # what says that a PR did not change (_fill_heavy)
Entry = collections.namedtuple("Entry", (*SIGN, "at", "data"))      # type: ignore[misc]  # one kept read: the signature, when it was read, the heavy fields
_flights: collections.defaultdict[str, threading.Lock] = collections.defaultdict(threading.Lock)   # #5068: repo -> one heavy refill of that repo at a time
FLIGHT_WAIT_S = 60
WAITED_REUSE_S = 1800      # #5068 (review of PR 5075): the wait for the other reader ran out: an unchanged PR read up to this long ago is good enough, only changed PRs are read (60 s wait + a full refill of ~100 s passed the 120 s step limit)
_heavy: dict[tuple[str, int], Entry] = {}    # #3949: (repo, number) -> Entry
_pass = globals().get("_pass") or {"at": float("inf")}   # #4587: when the watchdog's current pass started (inf = no pass: only reuse_s counts)
REFILL_MAX = 8    # #5930: unchanged PRs past reuse_s that ONE pass reads again (per repo), oldest first; the others keep their fields up to WAITED_REUSE_S (all of them at once passed a 60 s step budget)
def new_pass(now=None):
    """#4587: the watchdog starts a pass. A loop takes longer than reuse_s, so late steps re-read every unchanged PR the early steps of the SAME pass had read: an entry
    read since the pass started stays good (at most WAITED_REUSE_S, a stuck main loop must not keep it for ever). The merge path reads live (reuse_s 0)."""
    _pass["at"] = time.time() if now is None else now
    _pass["spent"] = {}    # #5930: repo -> stale PRs read again in this pass

WORKERS = 4    # #4587: the per-PR reads of one refill that are open at once (few: GitHub limits many calls at the same moment)

def _context():
    """#4587: -> install(): gives a worker thread the calling thread's GitHub context: the tick bounds (time cap, deadline, no-wait, cancel flag, call counters),
    the merge-path mark and the PR repo. Without it a worker would sit out a rate limit and read the default repo."""
    import ghcache, repos
    tick, merge, repo = dict(ghcache._TICK.__dict__), getattr(ghcache._MERGE, "n", 0), getattr(repos._T, "repo", None)
    def install():
        ghcache._TICK.__dict__.update(tick); ghcache._MERGE.n = merge; repos._T.repo = repo
    return install

_ctx = threading.local()   # #5068: .s = the reuse_s a read of THIS thread takes when it passes none

@contextlib.contextmanager
def reusing(s):
    """#5068: inside this block (this thread only) every read() that passes no reuse_s keeps the heavy fields of unchanged PRs for s seconds. The watchdog's step() sets it for its steps, so
    each step takes the loop's reads instead of its own (merge / runner processes never set it: they read live)."""
    prev = getattr(_ctx, "s", 0); _ctx.s = s
    try: yield
    finally: _ctx.s = prev

def read(gh, fields, limit=100, now=None, repo="", reuse_s=None) -> list[PullRequest] | None:
    """-> list of PR dicts with every asked field, or None (unreadable). repo = exactly one `--repo` for the list and the per-PR views.
    #3949: reuse_s > 0 (the watchdog only, never the merge path): a PR whose SIGN fields (updatedAt, head, merge state) are unchanged keeps its heavy fields read at most reuse_s seconds ago,
    so a loop makes ONE list call plus a view only for the PRs that changed (it was one `gh pr view` per open PR, one after the other, every loop)."""
    if reuse_s is None: reuse_s = getattr(_ctx, "s", 0)
    own_clock = now is None
    now = time.time() if now is None else now
    fields = [f for f in (fields.split(",") if isinstance(fields, str) else fields) if f]
    heavy = [f for f in fields if f in HEAVY]
    light = [f for f in fields if f not in HEAVY]
    if not heavy: return _list(gh, fields, limit, repo)[0]                # nothing that can be too large
    if now >= _small["until"]:
        prs, big = _list(gh, fields, limit, repo)
        if prs is not None: return prs
        if big: _small["until"] = now + SMALL_FOR_S                  # refused as too large: the small form from now on
    extra = [f for f in SIGN if f not in light] if reuse_s > 0 else []      # #5068: the reuse needs these to see a change; a reader that did not ask for updatedAt (red_stale, name_redo) could never reuse
    ask = (light or ["number"]) + extra
    prs = _list(gh, ask, limit, repo)[0]                                   # the retry, once
    if prs is None and "mergeStateStatus" in extra: prs = _list(gh, [f for f in ask if f != "mergeStateStatus"], limit, repo)[0]      # #5068: only GraphQL has the merge state; refused there = the same list without it goes over REST, as before the reuse
    if prs is None: return None
    # #5068: ONE reader at a time fills the heavy fields (reuse_s > 0): the tail steps used to start together, each found the reuse stale and each read EVERY PR (~5 REST calls a PR, 22 PRs
    # = ~100 s, nine steps abandoned at 120 s); the second reader now waits for the first and finds the PRs fresh. A wait that runs out goes on without the lock and reads only the changed PRs (a stuck reader never blocks a step for good).
    flight = _flights[repo]
    left = __import__("ghcache").quick_left()      # #5930: inside a step budget the wait takes at most a third of what is left, so the reads after it still fit
    wait = FLIGHT_WAIT_S if left is None else min(FLIGHT_WAIT_S, left / 3)
    with __import__("ghcache").waiting("lock pr-list", "lock" if reuse_s > 0 and flight.locked() else ""): held = flight.acquire(timeout=wait) if reuse_s > 0 else False
    try: prs = _fill_heavy(gh, prs, heavy, reuse_s if held or reuse_s <= 0 else max(reuse_s, WAITED_REUSE_S), now, repo, own_clock)
    finally:
        if held: flight.release()
    for p in prs or []:
        for f in extra: p.pop(f, None)      # type: ignore[misc]                               # added for the reuse only: the caller did not ask for it
    return prs

def _fill_heavy(gh, prs, heavy, reuse_s, now, repo, own_clock=False):
    """The per-PR heavy reads of read() (see there); -> prs, or None when one PR cannot be read.
    #5068: an entry is stamped with the time its OWN read ended (own clock), not the start of the whole refill: a refill of 22 PRs takes ~100 s, so the first PRs' entries were already older than reuse_s (90 s) when it ended.
    #4587: the reads run WORKERS at a time (they were one after another: ~25 PRs = over 100 s of one watchdog step); after the first unreadable PR no new read starts."""
    todo, stale = [], []
    for p in prs:
        if own_clock: now = time.time()
        k = (repo, p["number"]); sig = tuple(p.get(f) for f in SIGN)   # #5068: the merge state flips when the checks finish or fail, or main conflicts: a change = read again
        old = _heavy.get(k); old = old if hasattr(old, "at") else None      # #5068: a step still running the code from before a reload can leave an entry in the old form: read again, never fail on it
        same = old and all(a == b for f, a, b in zip(SIGN, old, sig) if f != "mergeStateStatus" or b is not None)      # a list read without the merge state (REST) compares the other two
        if reuse_s > 0 and sig[0] and sig[1] and same and 0 <= now - old.at < WAITED_REUSE_S and all(f in old.data for f in heavy):
            if now - old.at < reuse_s or old.at >= _pass["at"]: p.update({f: old.data[f] for f in heavy})
            else: stale.append((old.at, (p, k, sig), old))
            continue
        todo.append((p, k, sig))
    spent = _pass.get("spent", {}) if _pass["at"] != float("inf") else {}      # no watchdog pass = the part is per read
    part = sorted(stale, key=lambda s: s[0])[:max(0, REFILL_MAX - spent.get(repo, 0))]      # #5930
    spent[repo] = spent.get(repo, 0) + len(part)
    todo += [item for _, item, _ in part]
    for _, (p, _, _), old in stale: p.update({f: old.data[f] for f in heavy})      # the part is read again below and overwrites this
    failed = threading.Event()
    def fill(item):
        if failed.is_set(): return
        p, k, sig = item
        rc, out = gh("pr", "view", str(p["number"]), *(["--repo", repo] if repo else []), "--json", ",".join(HEAVY if reuse_s > 0 else heavy))      # #5068: with the reuse ALL heavy fields are read once, so the next reader finds the ones it needs
        try: more = json.loads(out) if rc == 0 else None
        except (ValueError, TypeError): more = None
        if not isinstance(more, dict): failed.set(); return          # a PR that cannot be read: the whole read is unreadable, not "no heavy data"
        p.update({f: v for f, v in more.items() if f in heavy})
        if reuse_s > 0 and sig[0] and sig[1]: _heavy[k] = Entry(*sig, time.time() if own_clock else now, {f: more[f] for f in HEAVY if f in more})
    if len(todo) > 1:
        with ThreadPoolExecutor(min(WORKERS, len(todo)), thread_name_prefix="pr-read", initializer=_context()) as pool: list(pool.map(fill, todo))
    elif todo: fill(todo[0])
    if failed.is_set(): return None
    if len(_heavy) > 300: _heavy.clear()
    return prs
