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

SCAN_DETAILS = ("body", "comments", "commits", "files")
SCAN_SIGN = ("headRefOid", "baseRefName", "updatedAt")
_scan_details: dict[tuple[str, int], tuple[tuple, float, dict]] = {}
_scan_small = {"until": 0.0}


@contextlib.contextmanager
def scanning():
    """Reuse only versioned PR details during a watchdog scan."""
    prev = getattr(_ctx, "scan", False)
    _ctx.scan = True
    try:
        yield
    finally:
        _ctx.scan = prev


def is_scanning():
    return getattr(_ctx, "scan", False)


def _scan(gh, fields, limit, now, repo):
    """The list, merge state and checks are live. A point read fills only missing fields."""
    details = [f for f in SCAN_DETAILS if f in fields]
    extra = ["number", *(f for f in SCAN_SIGN if f not in fields)]
    light = [f for f in fields if f not in details]
    ask = list(dict.fromkeys(light + extra))
    checks = "statusCheckRollup" in ask
    prs, big = (None, True) if checks and now < _scan_small["until"] else _list(gh, ask, limit, repo)
    if big and checks:
        if now >= _scan_small["until"]:
            _scan_small["until"] = now + SMALL_FOR_S
        prs, _ = _list(gh, [f for f in ask if f != "statusCheckRollup"], limit, repo)
    if prs is None:
        return None

    from ghcache import COMMENTS_KEEP

    # Older gh versions cannot select baseRefOid. REST exposes the base
    # SHA in the open list, without requiring one extra request per PR.
    from repos import pr_repo
    bases = {}
    if any(any(f not in p for f in details) for p in prs):
        rc, out = gh("api", f"repos/{repo or pr_repo()}/pulls?state=open&per_page=100")
        if not rc:
            bases = {p["number"]: p for p in (_load(out) or []) if isinstance(p, dict) and "number" in p}
    entries = []
    stale = []
    for p in prs:
        key = (repo, p["number"])
        rest = bases.get(p["number"], {})
        base = rest.get("base") or {}
        version = tuple(p.get(f) for f in SCAN_SIGN)
        base_sha = base.get("sha") if (rest.get("head") or {}).get("sha") == version[0] and base.get("ref") == version[1] else None
        sig = (*version, base_sha)
        old_sig, at, saved = _scan_details.get(key, ((), 0, {}))
        entries.append((p, key, sig, old_sig, at, saved))
        if all(sig) and sig == old_sig and now - at >= COMMENTS_KEEP:
            stale.append((at, key))
    refresh_keys = {key for _, key in sorted(stale)[:REFILL_MAX]}
    todo = []

    for p, key, sig, old_sig, at, saved in entries:
        # Refresh unchanged entries oldest first so a single tick does
        # not reread every comment after the edit-detection interval.
        if not all(sig) or sig != old_sig or now < at or key in refresh_keys:
            saved = {}
        missing = [f for f in details if f not in saved and f not in p]
        p.update({f: saved[f] for f in details if f in saved})
        if checks and "statusCheckRollup" not in p:
            missing.append("statusCheckRollup")
        if missing:
            todo.append((p, key, sig, at if saved else now, missing, saved))

    def fill(item):
        p, key, sig, at, missing, saved = item
        added_details = any(f in details for f in missing)
        ask = list(dict.fromkeys([*missing, *SCAN_SIGN])) if added_details and all(sig) else missing
        rc, out = gh("pr", "view", str(p["number"]), *(["--repo", repo] if repo else []), "--json", ",".join(ask))
        try:
            more = json.loads(out) if rc == 0 else None
        except (ValueError, TypeError):
            return False
        if not isinstance(more, dict) or not all(f in more for f in missing):
            return False
        moved = added_details and all(sig) and tuple(more.get(f) for f in SCAN_SIGN) != sig[:-1]
        if moved:
            for field in saved:
                p.pop(field, None)
        p.update({f: more[f] for f in missing})
        added = {f: more[f] for f in missing if f in details}
        if moved:
            p.update({f: more[f] for f in SCAN_SIGN if f in more})
            # The list's checks belong to the previous version. Defer
            # decisions for this PR until the next live scan.
            p["statusCheckRollup"] = []
        if added and all(sig) and not moved:
            _scan_details[key] = (sig, at, {**saved, **added})
        return True

    if not _fill(todo, fill):
        return None
    if len(_scan_details) > 300:
        _scan_details.clear()
    return [{f: p[f] for f in fields if f in p} for p in prs]


def _fill(todo, fill):
    """Use the existing per-list worker pool, stopping new reads after a failure."""
    failed = threading.Event()

    def work(item):
        if not failed.is_set() and not fill(item):
            failed.set()

    if len(todo) > 1:
        with ThreadPoolExecutor(min(WORKERS, len(todo)), thread_name_prefix="pr-read", initializer=_context()) as pool:
            list(pool.map(work, todo))
    elif todo:
        work(todo[0])
    return not failed.is_set()


def read(gh, fields, limit=100, now=None, repo="", reuse_s=None, *, scan=None) -> list[PullRequest] | None:
    """-> list of PR dicts with every asked field, or None (unreadable). repo = exactly one `--repo` for the list and the per-PR views.
    #3949: reuse_s > 0 (the watchdog only, never the merge path): a PR whose SIGN fields (updatedAt, head, merge state) are unchanged keeps its heavy fields read at most reuse_s seconds ago,
    so a loop makes ONE list call plus a view only for the PRs that changed (it was one `gh pr view` per open PR, one after the other, every loop)."""
    if reuse_s is None: reuse_s = getattr(_ctx, "s", 0)
    own_clock = now is None
    now = time.time() if now is None else now
    fields = [f for f in (fields.split(",") if isinstance(fields, str) else fields) if f]
    if scan is None:
        scan = is_scanning()
    if scan:
        return _scan(gh, fields, limit, now, repo)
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
    def fill(item):
        p, k, sig = item
        rc, out = gh("pr", "view", str(p["number"]), *(["--repo", repo] if repo else []), "--json", ",".join(HEAVY if reuse_s > 0 else heavy))      # #5068: with the reuse ALL heavy fields are read once, so the next reader finds the ones it needs
        try: more = json.loads(out) if rc == 0 else None
        except (ValueError, TypeError): more = None
        if not isinstance(more, dict): return False          # a PR that cannot be read: the whole read is unreadable, not "no heavy data"
        p.update({f: v for f, v in more.items() if f in heavy})
        if reuse_s > 0 and sig[0] and sig[1]: _heavy[k] = Entry(*sig, time.time() if own_clock else now, {f: more[f] for f in HEAVY if f in more})
        return True
    if not _fill(todo, fill): return None
    if len(_heavy) > 300: _heavy.clear()
    return prs
