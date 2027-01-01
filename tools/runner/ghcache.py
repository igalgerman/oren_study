"""#329: ONE GitHub reader. The watchdog calls refresh() once a minute: one batched GraphQL query (open issues with comments,
recent closed issues, recent PRs with comments/commits, lane branches) + the free `gh api rate_limit` -> .runs/gh_cache.json.
Every gh call of the runner, the per-lane polls, the panel (remote.py cloud) and the dashboard goes through call():
  - a READ the cache can answer (gh issue list/view, gh pr list/view, gh api .../branches/lane/<n>) is answered from it, no gh call;
  - anything else runs gh; a rate-limit answer ("API rate limit", "secondary rate limit") is retried after Retry-After / 60 s;
  - a WRITE marks its issue/PR dirty, so reads of it go to GitHub until the next refresh (lists: after any newer write).
A cache older than MAX_AGE (watchdog down) is never used: everything falls back to plain gh.
#469: two identities (the GitHub App and the owner login, two budgets). A rate-limited answer marks that identity limited
(.runs/gh_limited.json) and the same call runs at once as the other one (log 'switched to owner/app'); while one is limited, calls start
on the other. Both limited -> a short BOTH_WAIT, then retry. quick(s): every wait and timeout of the calls inside stays within s seconds
(owner questions: 10 s). Each real call is logged with its identity and caller: `python ghcache.py top [minutes]` = calls per minute per caller.
#1102: a repeated plain REST read (`gh api repos/...`, also --jq and --paginate) is a CONDITIONAL request: the ETag and the answer of each page are kept per
identity in .runs/gh_etag/, the next read sends If-None-Match, and a 304 (free: it does not count against the rate limit) returns the stored answer. Anything
that is not a clean 200 or a valid 304 is read again without the condition. `python ghcache.py saved [minutes]` = counted and saved (304) calls per reader.
#5777: unchanged data is not asked at all: the file / commit lists of a PR (same head and base) and the comment lists (same count and updatedAt, COMMENTS_KEEP at
most) are kept in .runs/gh_lists/, and one open PR list answers every reader for OPEN_LIST_S. Merge gates, live steps and a read after our own write ask GitHub.
#5704: beside the cache, .runs/gh_closed.json keeps number, title and state of EVERY closed task (closed_index(); filled one page per refresh). Only the filing warning
(tools/file.py) reads it: it answers no gh read.
#5802: comments GitHub refused in the big refresh query (RESOURCE_LIMITS_EXCEEDED) are asked again in small queries (_refetch_comments); .runs/gh_refused.log
says per refresh what was refused, what is left and the points: `python ghcache.py refused [minutes]`."""
from __future__ import annotations
import atomic_io as AW
import pr_rest, pr_read, issue_rest, datetime, hashlib, json, os, re, sys, threading, time
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from typing import Any
    from shapes import Deploy, GhCache, PullRequest, RepoCache, Task

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
CACHE, DIRTY, CALLS = RUNS / "gh_cache.json", RUNS / "gh_dirty.log", RUNS / "gh_calls.log"
REFRESH_LOG = RUNS / "gh_refresh.log"   # #3459: one line per successful cache refresh (time, duration, cache age before), kept KEEP_REFRESH s; also the SLOW / CUT causes
KEEP_REFRESH = 3 * 86400
SLOW_S = 120                            # #3459: a refresh that takes longer than this is logged with its cause
REFUSED_LOG = RUNS / "gh_refused.log"   # #5802: one line per refresh: the parts GitHub refused, what was done about the issue comments among them, the points without / with that; kept KEEP_REFRESH s
LIVE: dict[str, Any] = {}                               # #3459: the call a running refresh is in right now ({"call": "api graphql", "at": time}); the watchdog names it when it cuts a stuck refresh
STALE_LOG = RUNS / "gh_stale.log"   # #1106: one line per read that fell back to plain gh because the status file was stale or missing
MISS_LOG = RUNS / "gh_miss.log"   # #1248: one line per PR read that went to GitHub: "<ts> <reason> <caller>"
ETAGS = RUNS / "gh_etag"   # #1102: one small file per (identity, command line, page): {etag, out, ts}
ETAG_MAX_AGE = 86400       # s: a stored answer older than this is never sent a condition for
ETAG_MAX_BODY = 2_000_000  # chars: a bigger answer is not stored
ETAG_KEEP = 5000           # files kept, the least recently USED dropped first (~55 KB each). #5758: 400 lasted 70 s with 24 lanes, shorter than one pass, so unchanged data was paid for again
ETAG_PRUNE_S = 60          # s: the store is counted at most this often, not at every write
ETAG_ERR_MAX = 25_000      # bytes: rl_error() takes at most 2000 characters, at most 12 bytes each as JSON (24,000), plus the etag and the time
ETAG_PAGES = 30            # pages of one paged read (a runaway Link chain ends here)
MAX_AGE = 180              # s; the watchdog refreshes every ~60 s
CLOSED_KEEP = 300          # closed issues kept across refreshes (the panel's/cleanup's 300)
CLOSED_HISTORY_PAGES = 12  # #1730: bound the seven-day history read to 1200 issues
TRIES = 5                  # rate-limited calls: tries before the caller gets the error
ALARM_PCT = 20
LIMITED = RUNS / "gh_limited.json"   # #469: {"until": {who: ts}, "hits": [[ts, who, kind], ...]}
BOTH_WAIT = 5              # s: both identities limited -> wait this, then retry
KEEP_CALLS = 7200          # s of gh_calls.log kept (enough to find a burst afterwards)
OTHER = {"app": "owner", "owner": "app"}
OWNER_MIN_PCT = 50         # #911: a bot uses the owner login only above this % GraphQL left (it is the login of every Claude session and git)
STALE_LIMITED = 600        # #911: a read of a limited app is answered from a cache up to this old (s) instead of the owner login
ROLLUP_FINAL = ("SUCCESS", "FAILURE", "ERROR")   # #911: a PR's cached check rollup is final (the real `gh pr checks` decides)

import repos, budget
REPO, GAME = repos.INFRA, repos.GAME      # #792: INFRA (backlog) and GAME (game PRs; "" = one-repo mode), from config.toml only

# ---------- rate limit -> retry ----------
_RL = re.compile(r"rate limit|abuse detection", re.I)
def rate_limited(text): return bool(_RL.search(text or ""))

def rl_error(text):
    """#1240: True when `text` IS a rate-limit error answer (a short JSON {"message": ...} or a `gh:` / `API rate limit` line), not data that merely
    mentions the words (an issue body). Such an answer is never stored or replayed from a cache."""
    t = (text or "").strip()
    if not t or len(t) > 2000 or not rate_limited(t): return False
    try: v = json.loads(t)
    except ValueError: return t.startswith(("gh:", "API rate limit", "You have exceeded", "HTTP "))
    return isinstance(v, dict) and rate_limited(str(v.get("message", "")))

def refused(out):
    """#3834, pure: is `out` a rate-limit refusal? When the answer carries data (JSON objects with `data`, or lists, also several joined by `--paginate`: gh exits 1
    on partial GraphQL errors), only their `errors` lists and the text after the last JSON value (the stderr tail) are tested, never the data (an issue body can
    say 'rate limit'). Anything else (a message-only answer, plain text) is tested whole, as before."""
    t, errs, data = (out or "").lstrip(), [], False
    dec = json.JSONDecoder()
    while t:
        try: ans, end = dec.raw_decode(t)
        except ValueError: break
        if isinstance(ans, list) or (isinstance(ans, dict) and ans.get("data")): data = True
        elif not data: return rate_limited(out)
        if isinstance(ans, dict) and ans.get("errors"): errs.append(json.dumps(ans["errors"], ensure_ascii=False))
        t = t[end:].lstrip()
    return rate_limited(" ".join(errs)) or rate_limited(t) if data else rate_limited(out)

def observe_gql(data, who="app", now=None):
    """#1247: feed the guard with the `rateLimit{remaining limit resetAt}` of a real GraphQL answer."""
    rl = (data or {}).get("rateLimit") or {}
    try:
        reset = datetime.datetime.fromisoformat(str(rl["resetAt"]).replace("Z", "+00:00")).timestamp() if rl.get("resetAt") else None
        if rl.get("remaining") is not None and rl.get("limit"): budget.observe_gql(who, rl["remaining"], rl["limit"], reset, now)
    except (ValueError, TypeError): pass

def wait_s(text, default=60):
    m = re.search(r"retry[- ]after:?\s*(\d+)", text or "", re.I)
    return max(1, min(300, int(m[1]))) if m else default

# #365: set by runner.tick_mode inside a watchdog tick (per thread; survives a module reload): calls are bounded, no rate-limit sleeps
_TICK = globals().get("_TICK") or threading.local()
def tick_cap(): return getattr(_TICK, "cap", None)

# #5068: what a watchdog step waited for. step() sets _TICK.waits = new_waits(); a timed call (a subprocess, an HTTP request, a lock wait)
# runs inside `with waiting(label):`. The step's 'took' / 'abandoned' log line then names the slowest call, or the one it was still waiting for, by itself,
# and (#5638) the seconds and count of each kind. A thread the step starts and waits for gets the step's counters with carry().
KINDS = ("gh", "git fetch", "other git", "hc", "http", "lock")
_WAITS_LOCK = globals().get("_WAITS_LOCK") or threading.Lock()

def new_waits():
    """s / what = the slowest finished call, live = calls in flight, kinds = {kind: [s, n]} finished, busy/depth/since = wall time inside any counted call (side by side calls once)."""
    return {"s": 0.0, "what": "", "live": {}, "kinds": {}, "busy": 0.0, "depth": 0, "since": 0.0}

def kind_of(argv, hc=""):
    """Pure (#5638): the kind of a command, '' = none (it counts as the step's own code). hc = the herdr CLI's path."""
    argv = [str(x) for x in argv]
    if not argv: return ""
    if hc and argv[0] == hc: return "hc"
    prog = Path(argv[0]).stem.lower()
    if prog != "git": return prog if prog in ("gh", "hc", "http", "lock") else ""
    rest = iter(argv[1:])
    for x in rest:
        if x in ("-C", "-c", "--git-dir", "--work-tree"): next(rest, None)
        elif not x.startswith("-"): return "git fetch" if x == "fetch" else "other git"
    return "other git"

@contextmanager
def waiting(label, kind=None):
    w = getattr(_TICK, "waits", None)
    if w is None: yield; return
    kind = kind_of(label.split()) if kind is None else kind
    me, t0 = object(), time.time()
    with _WAITS_LOCK:
        w["live"][me] = (label, t0, kind)
        if kind:
            if not w.get("depth"): w["since"] = t0
            w["depth"] = w.get("depth", 0) + 1
    try: yield
    finally:
        t1 = time.time(); d = t1 - t0
        with _WAITS_LOCK:
            w["live"].pop(me, None)
            if d > w["s"]: w["s"], w["what"] = d, label
            if kind:
                k = w.setdefault("kinds", {}).setdefault(kind, [0.0, 0]); k[0] += d; k[1] += 1
                w["depth"] -= 1
                if not w["depth"]: w["busy"] = w.get("busy", 0.0) + t1 - w["since"]

def sleep_while(held, every=20):
    """A lock wait: sleep, then sleep again for as long as held()."""
    time.sleep(every)
    while held(): time.sleep(every)

def carry(fn):
    """#5638: fn for a thread started here: its calls are counted in THIS thread's step."""
    w = getattr(_TICK, "waits", None)
    def run(*a, **k):
        prev = getattr(_TICK, "waits", None); _TICK.waits = w
        try: return fn(*a, **k)
        finally: _TICK.waits = prev
    return run

def in_thread(fn):
    """#5785: fn for a worker thread the caller waits for. The caller's whole tick state holds there (tick cap, quick deadline, no-wait, memo,
    call count, waits, merge path), and a gh timeout seen there reaches the caller (#365)."""
    home, state, merge = _TICK.__dict__, dict(_TICK.__dict__), in_merge_reads()
    def run(*a, **k):
        mine = _TICK.__dict__
        prev, prev_merge = dict(mine), getattr(_MERGE, "n", 0)
        mine.update(state); _MERGE.n = merge
        try: return fn(*a, **k)
        finally:
            if mine.get("gh_down"): home["gh_down"] = True
            mine.clear(); mine.update(prev); _MERGE.n = prev_merge
    return run

def slow_text(w, now=None, took=None):
    """Pure (#5068): -> the words for a step's log line: the call it is still waiting for (an abandoned step), else the slowest finished call. '' when `w` is None.
    took (the step's seconds) adds (#5638) the seconds and count per kind, calls in flight included, and the rest as own code."""
    if w is None: return ""
    now = time.time() if now is None else now
    with _WAITS_LOCK:
        live = sorted(w["live"].values(), key=lambda v: v[1])
        kinds = {k: list(v) for k, v in w.get("kinds", {}).items()}
        busy = w.get("busy", 0.0) + (max(0.0, now - w["since"]) if w.get("depth") else 0.0)
    if live and now - live[0][1] >= w["s"]: text = f"waiting for {live[0][0]} for {now - live[0][1]:.0f} s"
    elif w["s"] > 0: text = f"slowest call {w['what']} {w['s']:.0f} s"
    else: text = "no timed call: the time went in the step's own code or a lock"
    if took is None: return text
    for v in live:
        if v[2]: k = kinds.setdefault(v[2], [0.0, 0]); k[0] += max(0.0, now - v[1]); k[1] += 1
    parts = ", ".join(f"{k} {kinds.get(k, [0.0, 0])[0]:.1f} s ({kinds.get(k, [0.0, 0])[1]})" for k in KINDS)
    return f"{text}; time: {parts}, own code {max(0.0, took - busy):.1f} s"

_clock = time.monotonic    # tests swap in a fake clock
_sleep = lambda s: time.sleep(s)   # #3824: tests swap in a recorder
class quick:
    """#469: inside, gh waits (rate-limit sleeps, timeouts) end by `seconds` from now. Nested: the earlier deadline wins."""
    def __init__(self, seconds): self.s = seconds
    def __enter__(self):
        self.prev = getattr(_TICK, "deadline", None)
        d = _clock() + self.s
        _TICK.deadline = min(d, self.prev) if self.prev is not None else d
        return self
    def __exit__(self, *a): _TICK.deadline = self.prev

class no_wait:
    """#911: inside, a rate limit is never waited for: a limited identity is not called again, a limit hit ends the call (rc 1, the rate-limit text) and the
    caller gives up at once. A runner pass wraps itself in it, so it never holds pass.lock while it waits for a reset (the next pass retries)."""
    def __enter__(self): self.prev = getattr(_TICK, "nowait", False); _TICK.nowait = True; return self
    def __exit__(self, *a): _TICK.nowait = self.prev

CLI_S = 25     # #2270: a CLI tool (startup.py, owner_q.py) never waits longer than this on GitHub

class cli_mode:
    """#2270: for a CLI tool run by a session: no rate-limit sleeps (a limited identity is skipped, a refusal ends the call) and every GitHub wait
    ends within CLI_S seconds, like a watchdog tick. A GraphQL refusal falls back to the owner login at once (see call())."""
    def __init__(self, seconds=CLI_S): self.q, self.n = quick(seconds), no_wait()
    def __enter__(self): self.q.__enter__(); self.n.__enter__(); return self
    def __exit__(self, *a): self.n.__exit__(*a); self.q.__exit__(*a)

def waiting_allowed(): return not getattr(_TICK, "nowait", False)

def quick_left():
    """Seconds left inside quick(), else None."""
    d = getattr(_TICK, "deadline", None)
    return None if d is None else max(0.0, d - _clock())

class gate_read:
    """#911: inside, a read is an owner-gate read (owner_q.comments): it may use the owner login when the app is limited."""
    def __enter__(self): self.prev = getattr(_TICK, "gate", False); _TICK.gate = True; return self
    def __exit__(self, *a): _TICK.gate = self.prev

class use_it_read:
    """#2282: inside, ONE read (the pass's launch issue list) may use the owner login when the app is limited; the OWNER_MIN_PCT guard (#911) still applies."""
    def __enter__(self): self.prev = getattr(_TICK, "use_it", False); _TICK.use_it = True; return self
    def __exit__(self, *a): _TICK.use_it = self.prev

def owner_pct():
    """Owner login GraphQL left in % from the cache, None when unknown."""
    r = ((load() or {}).get("rate_owner") or {}).get("graphql")
    return round(100 * r[0] / r[1]) if r and r[1] else None

def owner_allowed(cmd, now=None):
    """#911: may a bot fall back to the owner login for this call? A write, a gate read, and (#2270) a GraphQL read while the app's GraphQL is refused;
    only above OWNER_MIN_PCT (unknown budget counts as allowed: a question to the owner must not wait)."""
    if not (is_write(cmd) or getattr(_TICK, "gate", False) or getattr(_TICK, "use_it", False) or (resource_of(cmd) == "graphql" and is_limited("app", now, "graphql"))): return False
    p = owner_pct()
    return p is None or p > OWNER_MIN_PCT

def reset_wait(now=None):
    """#911: seconds until a bot may read again after a rate limit: 0 when the app is free or the owner login has budget (above
    OWNER_MIN_PCT and not limited); else the earlier reset of the limited identities."""
    now = time.time() if now is None else now
    until = _limits().get("until") or {}
    app = until.get("app", 0) - now
    if app <= 0: return 0
    own = until.get("owner", 0) - now
    p = owner_pct()
    if own <= 0 and (p is None or p > OWNER_MIN_PCT): return 0
    return int(max(1, min(app, own) if own > 0 else app))

def _limits():
    try: return json.loads(LIMITED.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def is_limited(who, now=None, res=None):
    """res None: any refusal of `who` (the old meaning). res 'graphql' / 'core' (#2270): only a refusal of that resource (or an unknown-resource one) counts,
    so a GraphQL refusal never blocks a REST call."""
    now = time.time() if now is None else now
    d = _limits(); u = (d.get("until") or {}).get(who, 0)
    if res is None: return u > now
    r = (d.get("res") or {}).get(who)
    if not r or not isinstance(r, dict): return u > now      # an old or malformed marker (#2304: a string entry): limited for everything
    return max(r.get(res, 0), r.get("both", 0)) > now

def resource_of(cmd):
    """#2270: which GitHub budget a call spends: 'graphql' (gh api graphql, gh issue/pr ...) or 'core' (REST)."""
    return "graphql" if _is_graphql(endpoint_of(cmd)) else "core"

def mark_limited(who, text, now=None, res=None, caller=None):
    """res: the budget of the call that was refused (resource_of); a text naming GraphQL always means graphql. #2270: every hit logs its caller."""
    now = time.time() if now is None else now
    d = _limits()
    w = wait_s(text)
    if not re.search(r"retry[- ]after:?\s*\d+", text or "", re.I):                    # #1247: no Retry-After: the real reset time of the GraphQL answers
        r = budget.reset_at(who, now)
        if r: w = max(1, min(3600, int(r - now) + 1))
    d.setdefault("until", {})[who] = now + w
    rs = "graphql" if re.search(r"graphql", text or "", re.I) else (res or "both")
    rd = d.setdefault("res", {}); rd[who] = rd[who] if isinstance(rd.get(who), dict) else {}      # #2304: a string entry (older format) is replaced, never crashes the writer
    rd[who][rs] = now + w
    kind = "secondary" if re.search(r"secondary|abuse", text or "", re.I) else "primary"
    d["hits"] = (d.get("hits") or [])[-19:] + [[now, who, kind]]
    caller = caller or caller_of(["gh"])
    _append(RUNS / "gh_limited.log", f"{now:.0f} {who} {rs} {kind} wait={w}s caller={caller}")
    _append(RUNS / "gh_limited_hits.log", f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now))} {who} {kind} {rs} caller={_who_called()} :: {(text or '')[:80]!r}")   # #2249
    try:
        RUNS.mkdir(parents=True, exist_ok=True)
        AW.write_text(LIMITED, json.dumps(d))
    except OSError: pass

def _who_called():
    """#2249: the first frame outside ghcache/remote/this plumbing: which tool keeps tripping the marker."""
    import inspect
    for f in inspect.stack()[2:]:
        n = os.path.basename(f.filename)
        if n not in ("ghcache.py", "remote.py", "runner.py") or f.function in ("tick", "main"): return f"{n}:{f.function}"
    return "?"

RATE_PROBE = None          # #2249: tests put a fake here: who -> {"graphql": [remaining, limit], "core": [...]}
PROBE_AGE, PROBE_MIN_PCT = 20, 10
_PROBE: dict[str, Any] = {}
def _real_rate(who, now):
    """The real remaining counts from `gh api rate_limit` (free), cached PROBE_AGE s; {} when unknown."""
    if RATE_PROBE: return RATE_PROBE(who) or {}
    if os.environ.get("OREN_TEST"): return {}                  # tests never run gh
    c = _PROBE.get(who)
    if c and now - c[0] < PROBE_AGE: return c[1]
    try:
        import remote
        r = _rate(lambda cmd: remote.sh(cmd))
    except Exception: r = {}
    _PROBE[who] = (now, r); return r

def cmd_resource(cmd):
    """#2249: 'core' for a REST call (gh api <path>), else 'graphql' (gh issue/pr ..., gh api graphql)."""
    return "core" if len(cmd) > 2 and cmd[1] == "api" and cmd[2] != "graphql" else "graphql"

def limited_for(who, cmd, now=None):
    """#2249: is `who` limited FOR THIS CALL? The marker is per resource (a GraphQL refusal never blocks REST) and is ignored when the
    real `gh api rate_limit` shows more than PROBE_MIN_PCT left on the call's resource (a local false marker must not block writes)."""
    now = time.time() if now is None else now
    res = cmd_resource(cmd)
    if cmd[1:3] == ["api", "rate_limit"] or not is_limited(who, now, res): return False   # #2270: per resource (a GraphQL refusal never blocks REST)
    r = _real_rate(who, now).get(res)
    if r and r[1] and 100 * r[0] / r[1] > PROBE_MIN_PCT: return False
    return True

def _switch_log(frm, to):
    _append(RUNS / "ghauth.log", f"{time.strftime('%Y-%m-%d %H:%M:%S')} {frm} rate limited: switched to {to} (#469)")

_5XX = re.compile(r"\bHTTP (?:500|502|503|504)\b|<title>\s*(?:500|502|503|504)\b|<html", re.I)
BACKOFF_5XX = (2, 5, 10)   # #3824: short waits between the tries of a GitHub 5xx answer (an error page)
def server_error(text):
    """#3824: True when `text` is a GitHub 5xx answer (`gh: HTTP 502`, or an HTML error page) and not data."""
    t = (text or "").lstrip()
    return bool(t) and not t.startswith(("{", "[")) and bool(_5XX.search(t[:2000]))

def short_error(text):
    """#3824: one short line for a failed answer: no HTML dump in the log."""
    m = re.search(r"HTTP (\d{3})[^\n<]*|<title>([^<]*)</title>", text or "", re.I)
    return (m[0] if m else (text or "").strip().splitlines()[0] if (text or "").strip() else "empty answer")[:80]

def with_retry(once, sleep=None, tries=TRIES, rl=True):
    """once() -> (rc, out). A rate-limit failure (rl=True) or a GitHub 5xx answer (#3824, short backoff, within quick(s)) is transient: wait and try again (up to `tries`), never raise."""
    n5 = 0
    for k in range(tries):
        rc, out = once()
        if rc == 0 or k == tries - 1: return rc, out
        if rl and refused(out): w = wait_s(out)
        elif server_error(out):
            w = BACKOFF_5XX[min(n5, len(BACKOFF_5XX) - 1)]; n5 += 1
            left = quick_left()
            if left is not None:
                if left <= 0: return rc, out
                w = min(w, left)
        else: return rc, out
        (sleep or _sleep)(w)

# ---------- reads vs writes ----------
_WRITE_SUB = {"issue": {"edit", "comment", "close", "reopen", "create", "delete", "lock", "unlock", "pin", "unpin", "transfer", "develop"},
              "pr": {"merge", "edit", "comment", "create", "close", "reopen", "ready", "review", "update-branch"},
              "run": {"rerun", "cancel", "delete"}}

def is_write(cmd):
    if len(cmd) < 2 or cmd[0] != "gh": return False
    if cmd[1] == "label": return True
    if cmd[1] == "api":
        args = cmd[2:]
        for i, a in enumerate(args):
            if a in ("-X", "--method") and i + 1 < len(args): return args[i + 1].upper() != "GET"
            if a.startswith("--method=") or (a.startswith("-X") and len(a) > 2): return a.split("=", 1)[-1].removeprefix("-X").upper() != "GET"
        if "graphql" in args: return any(a.startswith("query=") and a[6:].lstrip().startswith("mutation") for a in args)
        return any(a in ("-f", "-F", "--field", "--raw-field", "--input") or a.startswith(("--field=", "--raw-field=", "--input=")) or (a[:2] in ("-f", "-F") and "=" in a) for a in args)      # #5925 the attached spellings too
    return len(cmd) > 2 and cmd[2] in _WRITE_SUB.get(cmd[1], ())

def write_target(cmd):
    """The issue/PR number a write touches ('' = no issue/PR data: labels, workflow runs; 'new' = a created issue/PR: only lists change;
    '*' = unknown, #911: only when no number can be found in the command)."""
    if len(cmd) > 1 and cmd[1] in ("label", "run"): return ""
    pre = "g:" if GAME and any(GAME in str(a) for a in cmd) else ""       # #792: GAME PR 5 and INFRA issue 5 are two things
    if len(cmd) > 2 and cmd[1] in ("issue", "pr") and cmd[2] == "create": return "new"
    if len(cmd) > 2 and cmd[1] in ("issue", "pr"):
        skip = False
        for a in cmd[3:]:                                    # the first positional number, flag values skipped (`--repo X 911`)
            a = str(a)
            if skip: skip = False; continue
            if a.startswith("-"): skip = "=" not in a and a not in ("--squash", "--auto", "--merge", "--rebase", "--admin", "--delete-branch", "--web", "--disable-auto"); continue
            if a.lstrip("#").isdigit(): return pre + a.lstrip("#")
    if any(re.search(r"/issues/comments/\d+$", str(a)) for a in cmd): return "?"   # #1248: a comment edit/delete: no number known; drops views, not the PR lists
    m = next((re.search(r"/(?:issues|pulls)/(\d+)", a) for a in cmd if re.search(r"/(?:issues|pulls)/(\d+)", a)), None)
    if m: return pre + m[1]
    if len(cmd) > 2 and cmd[1] == "api" and any(re.search(r"/(?:issues|pulls)$", str(a)) for a in cmd): return "new"   # POST .../issues
    nums = {m2 for a in cmd for m2 in re.findall(r"(?:^|[=\s])(?:number|issueNumber|prNumber|n)=(\d+)$", str(a))}
    return pre + nums.pop() if len(nums) == 1 else "*"

def _append(path, line):
    try:
        RUNS.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f: f.write(line + "\n")
    except OSError: pass

def write_kind(cmd):
    """#1246: which kind of list a write can change: 'issue', 'pr', or None (unknown / both: REST /issues/n may be a PR)."""
    if len(cmd) > 1 and cmd[1] in ("issue", "pr"): return cmd[1]
    if any(re.search(r"/issues/comments/\d+$", str(a)) for a in cmd): return "issue"   # #1248: only the issue lists (the watchdog/owner_q/parked edit issue comments)
    paths = [str(a) for a in cmd if re.search(r"/(?:issues|pulls)(?:/|$)", str(a))]
    kinds = {"pr" if "/pulls" in a else "issue" for a in paths}
    return kinds.pop() if len(kinds) == 1 and not any("/issues" in a for a in paths) else None

def mark_dirty(target, now=None, kind=None, pre=""):
    """A write marks its target plus a list marker '@issue'/'@pr' (g: prefix for the GAME repo, #792). Without a known kind
    both list markers are written: an unknown write still drops every cached list (#1246)."""
    t = f"{now if now is not None else time.time():.3f}"
    _append(DIRTY, f"{t} {target}")
    if target.removeprefix(pre).isdigit():                                # #2289: which kind of thing the number is: a PR list re-reads only PR numbers
        for k in ((kind,) if kind else ("issue", "pr")): _append(DIRTY, f"{t} {pre}#{k}:{target.removeprefix(pre)}")
    for k in ((kind,) if kind else ("issue", "pr")):
        for p in ((pre,) if kind else ("", "g:")): _append(DIRTY, f"{t} {p}@{k}")
def caller_of(cmd):
    return f"{Path(sys.argv[0] or 'py').stem}:{cmd[1] if len(cmd) > 1 else ''}"

def endpoint_of(cmd):
    """Endpoint of a gh call with numbers/ids replaced and no query string (#848): 'repos/{o}/{r}/issues/{n}/comments';
    `gh issue list` -> 'issue list'. Never a token, never a query value. No spaces (one log field).
    #792: a call on the GAME repo ends in '@game' (`ghcache.py top` shows calls per repo)."""
    try:
        tag = "@game" if GAME and any(GAME in str(x) for x in cmd) else ""
        if len(cmd) > 2 and cmd[1] == "api":
            a = next((x for x in cmd[2:] if x == "graphql" or re.match(r"/?(repos|user|orgs|search|rate_limit|app|installation)", x)), "")
            if a == "graphql": return "graphql"
            parts = a.split("?")[0].strip("/").split("/")
            if len(parts) >= 3 and parts[0] == "repos": parts[1:3] = ["{o}", "{r}"]
            return ("/".join("{n}" if re.fullmatch(r"\d+", x) else "{sha}" if re.fullmatch(r"[0-9a-f]{40}", x) else x for x in parts)[:120] or "api") + tag
        return "_".join(str(x) for x in cmd[1:3] if not str(x).startswith("-"))[:40] + tag
    except Exception: return ""

def log_cost(label, cost, now=None, caller=None):
    """#911: the GraphQL points one read of `label` (refresh, gate, ...) cost, from its own `rateLimit{cost}`; `ghcache.py graphql` sums them per label.
    #2291: the line also names the caller (`caller=<script>:<cmd>`), so the points are summed per caller too."""
    if cost is not None: _append(CALLS, f"{now if now is not None else time.time():.0f} cost {label} graphql_cost={int(cost)} caller={caller or caller_of(['gh'])}")

def points_by_caller(t0, t1):
    """#2291: {caller: GraphQL points} between t0 and t1, from the `cost` lines of gh_calls.log (a line without a caller counts as its label)."""
    out = {}
    for l in _lines(CALLS):
        m = re.match(r"(\d+(?:\.\d+)?) cost (\S+) graphql_cost=(\d+)(?: caller=(\S+))?", l)
        if m and t0 <= float(m[1]) <= t1: out[m[4] or m[2]] = out.get(m[4] or m[2], 0) + int(m[3])
    return out

GQL_ALARM_PER_H = 1500     # #2291: GraphQL calls in the last hour above which the alarm fires
GQL_ALARM_FILE = RUNS / "gh_gql_alarm.json"

def _gql_last(f):
    """#2566: when the GraphQL alarm last fired (.runs/gh_gql_alarm.json); 0 when unknown."""
    try: return json.loads(Path(f).read_text(encoding="utf-8")).get("at", 0)
    except (OSError, ValueError): return 0

def gql_alarm(now=None, limit=GQL_ALARM_PER_H, tell=None, state=None, every_s=3600, calls=None):
    """#2291: GraphQL calls of the last hour above `limit` -> ONE alarm (console + push through alerts.raise_alarm) naming the top caller, then silent for
    `every_s`. Returns the alarm text, or '' (below the limit, or already told this hour). `tell(text)` is injectable (tests).
    `calls` = _calls() when the caller has just parsed the log (#5696)."""
    now = time.time() if now is None else now
    by = {}
    for t, _w, caller, ep in _calls() if calls is None else calls:
        if now - 3600 <= t <= now + 1 and _is_graphql(ep): by[caller] = by.get(caller, 0) + 1
    n = sum(by.values())
    if n <= limit: return ""
    f = Path(state) if state else GQL_ALARM_FILE
    last = _gql_last(f)
    if now - last < every_s: return ""
    try: f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps({"at": now}), encoding="utf-8")
    except OSError: pass
    top, tn = max(by.items(), key=lambda x: (x[1], x[0]))
    text = f"GraphQL calls {n}/h (limit {limit}); top caller {top} {tn}"
    try:
        if tell: tell(text)
        else:
            import alerts; alerts.raise_alarm("graphql-calls", "top-" + alerts.clean(top.split(":")[0]), text)
    except Exception: pass
    return text

def note_call(now=None, who="app", caller=None, endpoint="", status=""):
    """One real GitHub call. status '304' (#1102) = answered 'not modified': logged, but not a call that counts against the limit."""
    _tick_count("gh")      # #3949: the running watchdog step counts its real gh calls
    mix = getattr(_TICK, "call_mix", None)
    if mix is not None and endpoint:
        with _WAITS_LOCK:
            mix[endpoint] = mix.get(endpoint, 0) + 1
    _append(CALLS, f"{now if now is not None else time.time():.0f} {who} {caller or caller_of(['gh'])}" + (f" {endpoint.replace(' ', '_')}" if endpoint else "") + (f" {status}" if status else ""))

def _lines(path):
    try: return path.read_text(encoding="utf-8").splitlines()
    except OSError: return []

def _parse_calls():
    """gh_calls.log -> ([(ts, who, caller, endpoint)] counted calls, [same] 304 calls (#1102)). Old lines: endpoint ''; one-field lines: who/caller '?'."""
    out, saved = [], []
    for l in _lines(CALLS):
        f = l.split()
        if len(f) > 1 and f[1] == "cost": continue                      # #911: refresh cost lines are not calls
        try: row = (float(f[0]), f[1] if len(f) > 1 else "?", f[2] if len(f) > 2 else "?", f[3] if len(f) > 3 else "")
        except (IndexError, ValueError): continue
        (saved if len(f) > 4 and f[4] == "304" else out).append(row)
    return out, saved

def _calls():
    """The calls that count against the rate limit (200s, everything not answered 304)."""
    return _parse_calls()[0]

def _saved_calls():
    """#1102: the calls GitHub answered 304 Not Modified (free)."""
    return _parse_calls()[1]

def saved_by_reader(t0, t1):
    """#1102 (per-reader counts of #1086): {reader: (counted, saved 304)} between t0 and t1."""
    out = {}
    for i, rows in enumerate(_parse_calls()):
        for t, _w, caller, _e in rows:
            if t0 <= t <= t1:
                r = caller.split(":")[0]; v = list(out.get(r, (0, 0))); v[i] += 1; out[r] = tuple(v)
    return out

def saved_report(t0, t1):
    """#1102: counted and saved (304) calls per reader, and the share saved."""
    by = saved_by_reader(t0, t1)
    rows = [f"{r}: {n} counted, {m} saved (304), saved {round(100 * m / (n + m))}%" for r, (n, m) in sorted(by.items(), key=lambda x: (-sum(x[1]), x[0]))]
    n, m = sum(v[0] for v in by.values()), sum(v[1] for v in by.values())
    return "\n".join(rows + [f"total: {n} counted, {m} saved (304)" + (f", saved {round(100 * m / (n + m))}%" if n + m else "")])

def calls_per_min(now=None):
    now = time.time() if now is None else now
    return sum(1 for t, *_ in _calls() if now - 60 <= t <= now + 1)

def calls_by(now=None):
    now = time.time() if now is None else now
    out = {}
    for t, who, *_ in _calls():
        if now - 60 <= t <= now + 1: out[who] = out.get(who, 0) + 1
    return out

def top_report(t0, t1):
    """Calls per minute between t0 and t1: 'HH:MM  total  who n top-caller · ...' (find what bursts, #469)."""
    mins = {}
    tot = {}
    for t, who, caller, ep in _calls():
        if t0 <= t <= t1:
            caller = f"{caller} {ep}" if ep else caller
            tot[caller] = tot.get(caller, 0) + 1
            d = mins.setdefault(int(t // 60) * 60, {}).setdefault(who, {})
            d[caller] = d.get(caller, 0) + 1
    rows = []
    for m in sorted(mins):
        per = sorted(((sum(cs.values()), who, max(cs, key=cs.get)) for who, cs in mins[m].items()), key=lambda x: (-x[0], x[1]))
        rows.append(f"{time.strftime('%H:%M', time.localtime(m))}  {sum(n for n, _, _ in per)}  " + " · ".join(f"{w} {n} {c}" for n, w, c in per))
    if tot: rows += ["", "total by caller + endpoint:"] + [f"{n:6d}  {c}" for c, n in sorted(tot.items(), key=lambda x: (-x[1], x[0]))[:15]]
    return "\n".join(rows)

GQL_FREE = ("repos/", "rate_limit", "user", "orgs", "search", "app", "installation", "api")
# endpoint labels (endpoint_of): "graphql" and `gh <cmd> <sub>` labels such as pr_view, pr_checks, issue_view, issue_list = GraphQL;
# "repos/...", rate_limit, user, orgs, search, app, installation, api = REST. A new non-REST label counts as GraphQL: add REST ones to GQL_FREE.
def _is_graphql(ep): return bool(ep) and (ep == "graphql" or not ep.startswith(GQL_FREE))

def graphql_report(t0, t1):
    """#911: who spends the GraphQL budget between t0 and t1: calls per identity + caller + endpoint (`gh api graphql` and the
    `gh pr/issue ...` commands; REST endpoints are left out), then the points of the cache refreshes."""
    tot, cost = {}, {"refresh": 0}
    for t, who, caller, ep in _calls():
        if t0 <= t <= t1 and _is_graphql(ep):
            k = f"{who} {caller} {ep}"; tot[k] = tot.get(k, 0) + 1
    for l in _lines(CALLS):
        m = re.match(r"(\d+(?:\.\d+)?) cost (\S+) graphql_cost=(\d+)", l)
        if m and t0 <= float(m[1]) <= t1: cost[m[2]] = cost.get(m[2], 0) + int(m[3])
    rows = ["GraphQL calls by identity, caller, endpoint:"] + [f"{n:6d}  {k}" for k, n in sorted(tot.items(), key=lambda x: (-x[1], x[0]))[:15]]
    rows += [f"{k} cost: {v} points" for k, v in sorted(cost.items(), key=lambda x: (-x[1], x[0]))]
    return "\n".join(rows + ["points by caller:"] + [f"{v:6d}  {k}" for k, v in sorted(points_by_caller(t0, t1).items(), key=lambda x: (-x[1], x[0]))[:15]])

def _ts_ok(line, since):
    try: return float(line.split()[0]) >= since
    except (IndexError, ValueError): return False

def _dirty_since(ts):
    out = set()
    for l in _lines(DIRTY):
        try: t, what = l.split(" ", 1)
        except ValueError: continue
        try: ok = float(t) >= ts
        except ValueError: continue                                      # #726: a torn line is skipped
        if ok: out.add(what.strip())
    return out

# ---------- the cache ----------
def load() -> GhCache | None:
    try: return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception: return None

def _save(c: GhCache) -> None:
    RUNS.mkdir(parents=True, exist_ok=True)
    AW.write_text(CACHE, json.dumps(c, ensure_ascii=False), retries=4)   # #726: Windows WinError 5 while a reader holds the file

_SHARED: dict[str, Any]
_SHARED, _SHARED_LOCK = {"key": None, "c": None}, threading.Lock()

def _load_shared() -> GhCache | None:
    """#4587: the parsed cache for the READ-ONLY readers here (answer, pr_rollup, ...): parsed once per file version (path, mtime, size, inode),
    not once per gh call (every gh call of every watchdog step asks answer() first: hundreds of multi-MB json.loads per loop, each holding the GIL).
    A refresh writes a new file (atomic replace), so the next call parses it again. Callers must not change it; load() still gives a private copy."""
    try: s = CACHE.stat()
    except OSError: return None
    key = (str(CACHE), s.st_mtime_ns, s.st_size, s.st_ino)
    with _SHARED_LOCK:
        if _SHARED["key"] == key: return _SHARED["c"]
        c = load()
        _SHARED["key"], _SHARED["c"] = (key if c is not None else None), c
        return c

def view() -> GhCache | None:
    """#5847: the ONE public read-only reader: the shared parsed copy (_load_shared). Never change what it returns; a caller that changes the dict uses load()."""
    return _load_shared()

def _usable(now, max_age=None) -> GhCache | None:
    """The shared status dict when fresh enough, else None. Read only: it is the one parsed copy every reader shares (file.py, hygiene_summary.py too);
    a caller that changes it corrupts it for all readers until the next refresh, so copy it first (#4870)."""
    c = _load_shared()
    return c if c and now - c.get("ts", 0) <= (MAX_AGE if max_age is None else max_age) else None

def freshness(now=None, max_age=None):
    """#1106: ('ok'|'stale'|'missing', age in s) of the shared status file."""
    now = time.time() if now is None else now
    c = view()
    if not c: return "missing", None
    age = int(now - c.get("ts", 0))
    return ("ok" if age <= (MAX_AGE if max_age is None else max_age) else "stale"), age

def note_stale(state, age, now=None):
    """#1106: a reader could not use the file (stale or missing): say so, with the caller; it then reads GitHub itself."""
    _append(STALE_LOG, f"{now if now is not None else time.time():.0f} {state} {age if age is not None else '-'} {caller_of(['gh'])}")

def note_refresh(now, dur, age_before, cause=""):
    """#3459: one line `ts dur age_before [cause]` in gh_refresh.log; lines older than KEEP_REFRESH are dropped. dur '-' = an event line (a cut refresh), not a refresh."""
    _append(REFRESH_LOG, f"{now:.0f} {dur if isinstance(dur, str) else f'{dur:.0f}'} {age_before} {cause}".rstrip())
    try:
        keep = [l for l in _lines(REFRESH_LOG) if _ts_ok(l, now - KEEP_REFRESH)]
        REFRESH_LOG.write_text("".join(x + "\n" for x in keep), encoding="utf-8")
    except OSError: pass

def age_percentiles(t0, t1, qs=(0.5, 0.9)):
    """#3459, pure on the log: the cache age over TIME in [t0, t1] (it grows from 0 at each refresh until the next one, and until t1 after the last): the ages that
    the cache was younger than for q of the time. -> tuple of seconds per q; () when fewer than 2 refreshes lie in the window."""
    ts = sorted(float(l.split()[0]) for l in _lines(REFRESH_LOG) if len(l.split()) > 2 and l.split()[1] != "-" and _ts_ok(l, t0) and float(l.split()[0]) <= t1)
    if len(ts) < 2: return ()
    gaps = [b - a for a, b in zip(ts, ts[1:])] + ([t1 - ts[-1]] if t1 > ts[-1] else [])
    total = sum(gaps)
    def over(x): return sum(max(0.0, g - x) for g in gaps) / total      # share of the time the age was above x
    out = []
    for q in qs:
        lo, hi = 0.0, max(gaps)
        for _ in range(40):
            mid = (lo + hi) / 2
            if over(mid) > 1 - q: lo = mid
            else: hi = mid
        out.append(hi)
    return tuple(out)

def age_report(t0, t1):
    """#3459: `python3 tools/runner/ghcache.py age [hours]`: the median and 90th percentile cache age of the window, and the share of time over the 3 min target."""
    p = age_percentiles(t0, t1)
    if not p: return "no refreshes logged in this window"
    ts = sorted(float(l.split()[0]) for l in _lines(REFRESH_LOG) if len(l.split()) > 2 and l.split()[1] != "-" and _ts_ok(l, t0) and float(l.split()[0]) <= t1)
    gaps = [b - a for a, b in zip(ts, ts[1:])] + ([t1 - ts[-1]] if t1 > ts[-1] else [])
    over = sum(max(0.0, g - 180) for g in gaps) / sum(gaps)
    return f"cache age over {len(ts)} refreshes: median {p[0] / 60:.1f} min, p90 {p[1] / 60:.1f} min, over 3 min {over * 100:.0f}% of the time"

def stale_report(t0, t1):
    """#1106: the fallbacks of the window, per state and caller ('' when none)."""
    n, who = {}, {}
    for l in _lines(STALE_LOG):
        p = l.split()
        if len(p) < 4 or not _ts_ok(l, t0) or float(p[0]) > t1: continue
        n[p[1]] = n.get(p[1], 0) + 1; who[p[3]] = who.get(p[3], 0) + 1
    if not n: return ""
    return ", ".join(f"{k} {v}" for k, v in sorted(n.items())) + " | by reader: " + ", ".join(f"{k} {v}" for k, v in sorted(who.items()))

_COMMENTS = "comments(last:20){totalCount nodes{body createdAt updatedAt url author{login}}}"   # #911: no reaction users (owner_q.comments reads them itself), the last 20 only (more -> comments_cut -> real gh)
GAME_PRS = 50          # #3834: the game part of the cache query asks for fewer PRs / files / comments (RESOURCE_LIMITS_EXCEEDED on game.prs); more -> *_cut / not complete -> real gh
def _prs(n, files, comments):
    return (" prs:pullRequests(first:" + str(n) + ",orderBy:{field:UPDATED_AT,direction:DESC})@include(if:$full){nodes{number url title headRefName baseRefName body state isDraft"
      " mergedAt createdAt updatedAt closedAt labels(first:30){nodes{name}} mergeable mergeStateStatus autoMergeRequest{enabledAt} closingIssuesReferences(first:5){nodes{number}} headRefOid commits(last:1){nodes{commit{committedDate statusCheckRollup{state}}}} files(first:" + str(files) + "){totalCount nodes{path additions deletions}} comments(last:" + str(comments) + "){totalCount nodes{body createdAt url author{login}}}}}"   # #3643: lighter (RESOURCE_LIMITS_EXCEEDED); more -> *_cut -> real gh. #911: headRefOid for the CI wait; slim comments
      " openPrs:pullRequests(states:OPEN)@include(if:$full){totalCount}"
      " refs(refPrefix:\"refs/heads/lane/\",first:100,orderBy:{field:TAG_COMMIT_DATE,direction:DESC})@include(if:$full){pageInfo{hasNextPage} nodes{name target{... on Commit{committedDate}}}}")
_PRS = _prs(100, 50, 10)
_DEPLOYS = (" deploys:defaultBranchRef@include(if:$full){target{... on Commit{history(first:10){nodes{oid messageHeadline"   # #815: the deploy result
            " status{contexts{context state description targetUrl createdAt}}}}}}}")                                                  # (commit statuses) of the last main commits
_GAME_Q = ("query($go:String!,$gr:String!,$full:Boolean!){game:repository(owner:$go,name:$gr){" + _prs(GAME_PRS, 20, 5) + _DEPLOYS + "} rateLimit{cost remaining limit resetAt}}")   # #3834: the GAME repo's PRs are their OWN query (a second call after the infra one): in one query game.prs hit RESOURCE_LIMITS_EXCEEDED (measured: 1241 errors)
_Q = ("query($o:String!,$r:String!,$oc:String,$cc:String,$wo:Boolean!,$wc:Boolean!,$full:Boolean!){repository(owner:$o,name:$r){"
      "open:issues(states:OPEN,first:100,after:$oc,orderBy:{field:CREATED_AT,direction:DESC})@include(if:$wo){totalCount pageInfo{hasNextPage endCursor}"
      " nodes{number title body url state author{login} createdAt updatedAt closedAt labels(first:30){nodes{name}} " + _COMMENTS + "}}"
      " closed:issues(states:CLOSED,first:100,after:$cc,orderBy:{field:UPDATED_AT,direction:DESC})@include(if:$wc){totalCount pageInfo{hasNextPage endCursor}"
      " nodes{number title url state createdAt updatedAt closedAt labels(first:30){nodes{name}}}}"
      " " + _PRS + " main:defaultBranchRef{name target{... on Commit{oid committedDate statusCheckRollup{state contexts(first:60){nodes{__typename ... on CheckRun{name conclusion status} ... on StatusContext{context state}}}}}}}" + _DEPLOYS + "} rateLimit{cost remaining limit resetAt}}")   # #911: the cost of every refresh is logged

REFETCH_SIZE = 20          # #5802: issues in one small comments query (~1 point)
REFETCH_MAX = 8            # ...and such queries in one refresh: at most 8 points a minute; what is left waits for the next refresh
_SEEN = {"parts": {}, "cost": 0, "extra": 0}      # #5802: of the refresh in progress: {part GitHub refused: times}, points of the refresh queries, points of the small ones

def _nn(conn):
    """#3643, pure: the nodes of a GraphQL connection without the nulls GitHub returns for a part it refused (RESOURCE_LIMITS_EXCEEDED)."""
    return [n for n in ((conn or {}).get("nodes") or []) if isinstance(n, dict)]

def _heal(new, prev):
    """#3643, pure: an entry whose comments GitHub refused (flag _nocomments) takes the comments of the cached entry with the same number
    (or stays comments_cut -> readers go to gh); good cached data is never replaced by empty.
    #5892: when the entry changed since that copy (updatedAt), the copy is kept but marked comments_cut: an old FIX verdict was read as the current one."""
    old = {p.get("number"): p for p in prev or [] if isinstance(p, dict)}
    for d in new:
        if not d.pop("_nocomments", False): continue
        o = old.get(d.get("number"))
        if o and "comments" in o: d["comments"] = o["comments"]; d.pop("comments_cut", None); (o.get("comments_cut") or o.get("updatedAt") != d.get("updatedAt")) and d.update(comments_cut=True)
    return new

def _flat(node, issue=False):
    """issue=True (#5802, the open issues): a comment list with null entries, or empty with a count, is refused too; a PR keeps what it got, marked cut."""
    d = dict(node)
    if isinstance(d.get("labels"), dict): d["labels"] = [{"name": l["name"]} for l in _nn(d["labels"])]
    if "comments" in d and (d["comments"] is None or (isinstance(d["comments"], dict) and d["comments"].get("nodes") is None)):
        d["comments"] = {"nodes": [], "totalCount": 1}; d["_nocomments"] = True      # refused part: cut, healed from the cache
    if isinstance(d.get("comments"), dict):
        cs = d["comments"]; d["comments"] = _nn(cs)             # #3643: a null entry inside the list is dropped too
        if issue and (len(d["comments"]) < len(cs.get("nodes") or []) or (cs.get("totalCount", 0) and not d["comments"])): d["_nocomments"] = True   # #5802: null entries, or a count without entries: refused too
        if cs.get("totalCount", 0) > len(d["comments"]): d["comments_cut"] = True   # #637: only the last ones cached -> reads of comments go to gh
    if isinstance(d.get("commits"), dict):
        nodes = _nn(d["commits"])
        d["commits"] = [{"committedDate": (c.get("commit") or {}).get("committedDate", "")} for c in nodes]
        st = ((nodes[-1].get("commit") or {}).get("statusCheckRollup") or {}).get("state") if nodes else None   # panel: CI red = FAILURE/ERROR
        d["statusCheckRollup"] = [{"state": st, "conclusion": st}] if st else []   # watchdog green checks read conclusion (review #341)
    if isinstance(d.get("files"), dict):                                 # #2289: the files of a PR (merge scan, conflicts, mergegap): more than cached -> files_cut -> real read
        fs = d["files"]; d["files"] = _nn(fs)
        if fs.get("totalCount", 0) > len(d["files"]): d["files_cut"] = True
    if isinstance(d.get("closingIssuesReferences"), dict): d["closingIssuesReferences"] = _nn(d["closingIssuesReferences"])
    return d

def _collapsed_red(items, fields):
    """#4359, pure: True when a read asks for `statusCheckRollup` and a returned PR holds only the cache's ONE nameless rollup state, and it is red
    (FAILURE/ERROR). That entry is no check: the pre-check, the fix round and the merge gate need the named checks (newest run per check), so the real
    `gh` answers. Green / pending / none stay cached."""
    if "statusCheckRollup" not in fields: return False
    return any(len(r := x.get("statusCheckRollup") or []) == 1 and not r[0].get("name") and not r[0].get("context")
               and (r[0].get("state") or "").upper() in ("FAILURE", "ERROR") for x in items or [])

def lead_json(out):
    """#3643, pure: the leading JSON value of `out` (anything after it, e.g. stderr text, is ignored); None when there is none."""
    try: return json.JSONDecoder().raw_decode((out or "").lstrip())[0]
    except ValueError: return None

def error_parts(ans):
    """#5802, pure: {part: times} of the GraphQL `errors` of an answer; a part is the error's path with the numbers as * (repository.open.nodes.*.comments), or its type without a path."""
    out = {}
    for e in (ans or {}).get("errors") or []:
        if not isinstance(e, dict): continue
        k = ".".join("*" if isinstance(x, int) else re.sub(r"^i\d+$", "i*", str(x)) for x in e.get("path") or []) or str(e.get("type") or "?")
        k = re.sub(r"\s+", "_", k); out[k] = out.get(k, 0) + 1
    return out

def errors_text(ans, n=200):
    """#3643, pure: the first n chars of the GraphQL `errors` list of an answer ('' when none): the error text, never the data."""
    errs = (ans or {}).get("errors")
    return json.dumps(errs, ensure_ascii=False)[:n] if errs else ""

def note_error(text, now=None):
    """#3643: remember the last refresh error (.runs/gh_cache_error.json) so the stale-cache alarm can name it. Never raises."""
    try: (RUNS / "gh_cache_error.json").write_text(json.dumps({"at": time.time() if now is None else now, "text": str(text)[:200]}), encoding="utf-8")
    except Exception: pass

def last_error():
    try: return json.loads((RUNS / "gh_cache_error.json").read_text(encoding="utf-8")).get("text", "")
    except Exception: return ""

STALE_ALARM_S = 15 * 60

def stale_alarm(st, cache_ts, now, err=""):
    """#3643, pure: cache older than 15 min while the watchdog runs -> ONE alarm line per episode naming the last error; None otherwise. st = dict the caller keeps."""
    age = now - (cache_ts or 0)
    if age <= STALE_ALARM_S: st.clear(); return None
    if st.get("alarmed"): return None
    st["alarmed"] = True
    return f"GH CACHE STALE: not refreshed for {int(age // 60)} min · last error: {err or 'none recorded'}"

def _gql(run, cmd, key="repository", label="refresh"):
    """One GraphQL call: retry on a 5xx, keep the data of a partial answer (rc 1 with data, #3643), raise on no data. -> the answer's `data` dict."""
    rc, out = with_retry(lambda: run(cmd), tries=len(BACKOFF_5XX) + 1, rl=False)   # #3824: a 5xx answer is tried again
    if rc and server_error(out): raise RuntimeError(f"gh graphql rc {rc}: {short_error(out)} (after {len(BACKOFF_5XX) + 1} tries)")
    if rc:                                                              # #3643: rc 1 with data = a partial GraphQL error: keep the data, log the errors
        ans = lead_json(out)                                            # real gh output: the JSON, then a `gh: <message>` line from stderr
        if not (isinstance(ans, dict) and (ans.get("data") or {}).get(key)):
            raise RuntimeError(f"gh graphql rc {rc}: {(errors_text(ans) if isinstance(ans, dict) else '') or out.strip()[:200]}")
        note_error(errors_text(ans) or f"rc {rc} with data")
        for k, v in error_parts(ans).items(): _SEEN["parts"][k] = _SEEN["parts"].get(k, 0) + v     # #5802
    try:
        data = (lead_json(out) or {})["data"]
        cost = (data.get("rateLimit") or {}).get("cost")
        _SEEN["extra" if label == "refresh-comments" else "cost"] += cost or 0
        observe_gql(data)
        log_cost(label, cost)                                           # #911: measured, `ghcache.py graphql` shows it (#3834: the game query has its own label)
        return data
    except (ValueError, KeyError, TypeError): raise RuntimeError(f"gh graphql: unexpected answer {out.strip()[:200]}")

def _query(run, full, open_cur=None, closed_cur=None, want_open=True, want_closed=True):
    o, r = REPO.split("/", 1)
    cmd = ["gh", "api", "graphql", "-f", f"query={_Q}", "-f", f"o={o}", "-f", f"r={r}",
           "-F", f"wo={str(want_open).lower()}", "-F", f"wc={str(want_closed).lower()}", "-F", f"full={str(full).lower()}"]
    if open_cur: cmd += ["-f", f"oc={open_cur}"]
    if closed_cur: cmd += ["-f", f"cc={closed_cur}"]
    try: repo = _gql(run, cmd)["repository"]
    except (KeyError, TypeError): raise RuntimeError("gh graphql: unexpected answer (no repository)")
    if GAME and full:                                                   # #3834: the GAME repo's PRs: a second, light query (cost 3); a failure keeps the infra data
        go, gr = GAME.split("/", 1)
        try:
            game = _gql(run, ["gh", "api", "graphql", "-f", f"query={_GAME_Q}", "-f", f"go={go}", "-f", f"gr={gr}", "-F", "full=true"], "game", "refresh-game").get("game")
            if game: repo = {**repo, "game": game}
        except RuntimeError as e: note_error(f"game query: {e}")
    return repo

def deploys_of(node) -> list[Deploy]:
    """#815, pure: a repository node -> [{oid, title, ctx: {context: {state, description, url}}}] of the last main commits, newest first."""
    hist = _nn(((((node or {}).get("deploys") or {}).get("target") or {}).get("history")))      # #3643: null history nodes dropped
    return [{"oid": c.get("oid", ""), "title": c.get("messageHeadline", ""),
             "ctx": {x.get("context", ""): {"state": x.get("state", ""), "description": x.get("description") or "", "url": x.get("targetUrl") or "", **({"at": x["createdAt"]} if x.get("createdAt") else {})}
                     for x in [x for x in (((c.get("status") or {}).get("contexts")) or []) if isinstance(x, dict)]}} for c in hist if c.get("oid")]

def deploy_runs_of(answer):
    """#3725, pure: the answer of `actions/workflows/deploy.yml/runs` -> [{id, status, conclusion}] newest first (the call asks for 10); [] for anything else.
    The conclusion tells a cancelled run (which still posts a failed `deploy` status) from a real failure."""
    runs = (answer or {}).get("workflow_runs") if isinstance(answer, dict) else None
    return [{"id": r["id"], "status": r.get("status") or "", "conclusion": r.get("conclusion") or ""} for r in (runs if isinstance(runs, list) else []) if isinstance(r, dict) and isinstance(r.get("id"), int)]

def _deploy_runs(run, prev):
    """#3725: the deploy.yml runs of INFRA and GAME, one REST call each per refresh (the watchdog's one read, never per board write). A repo whose read fails keeps its previous list."""
    out = {}
    for r in [x for x in (REPO, GAME) if x]:
        try:
            rc, txt = run(["gh", "api", f"repos/{r}/actions/workflows/deploy.yml/runs?per_page=10"])
            got = deploy_runs_of(lead_json(txt)) if rc == 0 else None
        except Exception: got = None
        out[r] = got if got is not None else (prev or {}).get(r) or []
    return out

def main_ci_of(repo, now=None):
    """#1120: pure: the repository node -> {state, oid, committedDate, at} of the default branch head ('' state = no checks yet), or None."""
    t = ((repo or {}).get("main") or {}).get("target") or {}
    if not t.get("oid"): return None
    ro = t.get("statusCheckRollup") or {}; st = ro.get("state") or ""; run = None
    nodes = _nn(ro.get("contexts"))
    if st in ("FAILURE", "ERROR") and nodes:     # #2599: cancelled / skipped runs are not red: only a real failure counts, and the alarm names the run
        bad = [n.get("name") or n.get("context") or "?" for n in nodes if n.get("conclusion") in ("FAILURE", "TIMED_OUT", "STARTUP_FAILURE", "ACTION_REQUIRED") or n.get("state") in ("FAILURE", "ERROR")]
        if bad: run = bad[0]
        else: st = "SUCCESS"
    d = {"state": st, "oid": t["oid"], "committedDate": t.get("committedDate", ""), "at": time.time() if now is None else now}
    if run: d["run"] = run
    return d

def write_main_ci(repo, now=None, path=None):
    """#1120: .runs/main_ci.json from the refresh we already made. Never raises."""
    try:
        d = main_ci_of(repo, now)
        if d: (path or RUNS / "main_ci.json").write_text(json.dumps(d), encoding="utf-8")
    except Exception: pass

def refresh_costs(minutes=60, now=None):
    """#911: the graphql cost (points) of each refresh in the last `minutes`, oldest first."""
    now = time.time() if now is None else now
    out = []
    for l in _lines(CALLS):
        f = l.split()
        try:
            if len(f) >= 4 and f[1] == "cost" and f[2] == "refresh" and f[3].startswith("graphql_cost=") and now - 60 * minutes <= float(f[0]): out.append(int(f[3].split("=", 1)[1]))
        except ValueError: pass
    return out

def pr_reads(t0, t1):
    """#1108: the PR list/view reads that went to GitHub (not the cache) between t0 and t1, per reader: {caller: n}. The PR data with its checks
    (rollup, mergeable, merge state, comments) is one GraphQL query per refresh; a read that still shows up here is a field the cache lacks."""
    out = {}
    for t, _w, caller, ep in _calls():
        if t0 <= t <= t1 and ep.split("@")[0] in ("pr_list", "pr_view", "pr_checks"): out[caller] = out.get(caller, 0) + 1
    return out

_GATED_C = "comments(last:100){totalCount nodes{body createdAt url author{login} reactionGroups{content users(first:20){totalCount nodes{login}}}}}"   # #637: reactions (owner_q)

def gated_issues(opn: list[Task]) -> list[int]:
    """#911: the open issues whose cached comments need the reacting users: ONLY the owner_q pinned questions issue (the gate reads the
    owner's thumbs-up from it). #1029: not the archive issues that hold moved owner-q comments: an archived question carries its reaction
    as a marker, so fetching their reaction users every minute (~9 points each) was pure waste. Everything else is cached without reactions."""
    nums = set()
    try:
        q = json.loads((RUNS / "owner_q.json").read_text(encoding="utf-8")).get("issue")
        if q and any(i["number"] == int(q) for i in opn): nums.add(int(q))
    except (OSError, ValueError, TypeError): pass
    return sorted(nums)

def _gated_comments(run, nums):
    """One query for the comments (with reaction users) of the gated issues -> {number: flat issue fragment}."""
    o, r = REPO.split("/", 1)
    q = "query($o:String!,$r:String!){repository(owner:$o,name:$r){" + " ".join(f"i{n}:issue(number:{n}){{{_GATED_C}}}" for n in nums) + "} rateLimit{cost remaining limit resetAt}}"
    rc, out = run(["gh", "api", "graphql", "-f", f"query={q}", "-f", f"o={o}", "-f", f"r={r}"])
    if rc: return {}
    try:
        data = json.loads(out)["data"]
        cost = (data.get("rateLimit") or {}).get("cost")
        observe_gql(data)
        log_cost("refresh", cost); _SEEN["cost"] += cost or 0
        repo = data["repository"]
        return {n: _flat({"comments": repo[f"i{n}"]["comments"]}, issue=True) for n in nums if repo.get(f"i{n}")}
    except (ValueError, KeyError, TypeError): return {}

def _refetch_comments(run, opn, prev):
    """#5802: the open issues whose comments GitHub refused in the big query (flag _nocomments). The cached copy is kept when the issue did not change
    since; the others are asked again in small queries (in-progress first; what is refused there once more in quarter-size ones), at most REFETCH_MAX per
    refresh and none while the budget guard is critical. What is still missing keeps any older copy but stays comments_cut (a reader asks GitHub)
    and carries `comments_refused`, so the next refresh asks again. -> {issues, fetched, kept, left, in_progress_left}."""
    old = {p.get("number"): p for p in prev or [] if isinstance(p, dict)}
    def current(d):
        o = old.get(d["number"]) or {}
        return "comments" in o and not o.get("comments_refused") and (o["comments"] or not o.get("comments_cut")) and o.get("updatedAt") == d.get("updatedAt")
    refused = [d for d in opn if d.get("_nocomments")]
    busy = lambda d: any(l["name"] == "in-progress" for l in d.get("labels") or [])
    ask = {d["number"]: d for d in sorted((d for d in refused if not current(d)), key=lambda d: not busy(d))}
    n, calls, (o, r) = len(ask), 0, REPO.split("/", 1)
    try:
        for size in (REFETCH_SIZE, REFETCH_SIZE // 4):
            nums = list(ask)
            for part in [nums[k:k + size] for k in range(0, len(nums), size)]:
                if calls >= REFETCH_MAX or budget.level("app", path="graphql") == "critical": break
                calls += 1
                q = "query($o:String!,$r:String!){repository(owner:$o,name:$r){" + " ".join(f"i{x}:issue(number:{x}){{{_COMMENTS}}}" for x in part) + "} rateLimit{cost remaining limit resetAt}}"
                got = _gql(run, ["gh", "api", "graphql", "-f", f"query={q}", "-f", f"o={o}", "-f", f"r={r}"], label="refresh-comments")["repository"]
                for x in part:
                    f = _flat({"comments": (got.get(f"i{x}") or {}).get("comments")}, issue=True)
                    if f.get("_nocomments"): continue
                    d = ask.pop(x); d.pop("_nocomments"); d.pop("comments_cut", None); d.update(f)
    except RuntimeError as e: note_error(f"comments query: {e}")         # GitHub fails now: the rest waits for the next refresh
    _heal(opn, prev)
    for d in ask.values(): d.update(comments_cut=True, comments_refused=True)
    return {"issues": len(refused), "fetched": n - len(ask), "kept": len(refused) - n, "left": len(ask), "in_progress_left": sum(map(busy, ask.values()))}

def note_refused(now, st):
    """#5802: the gh_refused.log line of one refresh: `ts issues=N fetched=N kept=N left=N in_progress_left=N cost=<refresh>+<small queries> parts=<part>:<times>,...`."""
    parts = ",".join(f"{k}:{v}" for k, v in sorted(_SEEN["parts"].items(), key=lambda x: (-x[1], x[0]))[:12]) or "-"
    _append(REFUSED_LOG, f"{now:.0f} " + " ".join(f"{k}={v}" for k, v in st.items()) + f" cost={_SEEN['cost']}+{_SEEN['extra']} parts={parts}")
    try:
        keep = [l for l in _lines(REFUSED_LOG) if _ts_ok(l, now - KEEP_REFRESH)]
        REFUSED_LOG.write_text("".join(x + "\n" for x in keep), encoding="utf-8")
    except OSError: pass

def refused_report(t0, t1):
    """#5802: `python3 tools/runner/ghcache.py refused [minutes]`: which parts of the refresh GitHub refused and in how many refreshes, the issues left without current comments, the points without / with the small queries."""
    rows, parts = [], {}
    for l in _lines(REFUSED_LOG):
        m = re.fullmatch(r"(\d+) issues=(\d+) fetched=(\d+) kept=(\d+) left=(\d+) in_progress_left=(\d+) cost=(\d+)\+(\d+) parts=(\S+)", l.strip())
        if not m or not t0 <= int(m[1]) <= t1: continue
        rows.append([int(x) for x in m.groups()[:8]])
        for p in m[9].split(",") if m[9] != "-" else []:
            k, v = p.rsplit(":", 1); a = parts.setdefault(k, [0, 0]); a[0] += 1; a[1] += int(v)
    if not rows: return "no refreshes logged in this window"
    n, tot, last = len(rows), [sum(c) for c in zip(*rows)], rows[-1]
    hit = sum(1 for l in rows if l[1])
    return "\n".join([f"issue comments refused in {hit} of {n} refreshes: {tot[1]} in all, {tot[2]} fetched again, {tot[3]} kept (issue unchanged), {tot[4]} left",
                      f"last refresh: {last[1]} refused, {last[4]} left, {last[5]} of them in progress",
                      f"cost per refresh: {tot[6] / n:.1f} before, {(tot[6] + tot[7]) / n:.1f} after; in all {tot[6] + tot[7]} points"]
                     + [f"{a[1]:6d} in {a[0]} refreshes  {k}" for k, a in sorted(parts.items(), key=lambda x: (-x[1][1], x[0]))])

def merge_closed(prev: list[Task], new: list[Task], open_nums, keep=CLOSED_KEEP) -> list[Task]:
    """Pure: closed issues = this refresh's page + the ones kept from before, minus issues open again; newest closedAt first."""
    by = {i["number"]: i for i in prev if i["number"] not in open_nums}
    by.update({i["number"]: i for i in new if i["number"] not in open_nums})
    return sorted(by.values(), key=lambda i: i.get("closedAt") or "", reverse=True)[:keep]

# ---------- #5704: the index of every closed task ----------
INDEX_RETRY_S = 3600       # short of GitHub's total after a full pass (closed while the watchdog was down): fill again, at most once an hour
_IDX_Q = ("query($o:String!,$r:String!,$cc:String){repository(owner:$o,name:$r){closedIndex:issues(states:CLOSED,first:100,after:$cc,orderBy:{field:CREATED_AT,direction:ASC})"
          "{pageInfo{hasNextPage endCursor} nodes{number title}}} rateLimit{cost remaining limit resetAt}}")      # oldest first: a close or reopen never shifts the pages still to come

def closed_index_path(): return CACHE.with_name("gh_closed.json")

def _index_load():
    try:
        d = json.loads(closed_index_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and isinstance(d.get("items"), dict) else {"items": {}}
    except (OSError, ValueError): return {"items": {}}

def closed_index():
    """-> [{number, title, state}] of every closed task known ([] when there is no index). It may be partly filled."""
    return [{"number": int(n), "title": t, "state": "CLOSED"} for n, t in _index_load()["items"].items()]

def _index_step(run, closed, open_nums, total, now):
    """One refresh of the index: the closed tasks this refresh saw go in, the open ones out, and while it is short of GitHub's total ONE more page is read."""
    old = _index_load(); items = {k: v for k, v in old["items"].items() if int(k) not in open_nums}
    items.update({str(i["number"]): i.get("title") or "" for i in closed})
    cur, done, err = old.get("cursor"), old.get("done_at"), ""
    if len(items) >= total:
        if cur: cur, done = None, now
    elif cur or done is None or now - done > INDEX_RETRY_S:
        o, r = REPO.split("/", 1)
        try:
            page = _gql(run, ["gh", "api", "graphql", "-f", f"query={_IDX_Q}", "-f", f"o={o}", "-f", f"r={r}", *(["-f", f"cc={cur}"] if cur else [])], label="closed-index")["repository"]["closedIndex"]
            items.update({str(i["number"]): i.get("title") or "" for i in _nn(page) if i["number"] not in open_nums})
            info = page["pageInfo"]
            cur, done = (info["endCursor"], done) if info.get("hasNextPage") else (None, now)
        except (RuntimeError, KeyError, TypeError) as e: err = str(e)[:200]      # kept in the index file, never over the refresh's own last error; the same page again at the next refresh
    new = {"items": items, "cursor": cur, "done_at": done, "error": err}
    if new != old: AW.write_text(closed_index_path(), json.dumps(new, ensure_ascii=False), retries=4)

def _sessions(opn):
    """#6817: the in-progress issues by where their worker runs (.runs/<n>/where, runner.where_of) -> {'local': [n], 'cloud': [n]}."""
    s = {"local": [], "cloud": []}
    for i in opn:
        if not any(l["name"] == "in-progress" for l in i.get("labels") or []): continue
        try: where = (RUNS / str(i["number"]) / "where").read_text(encoding="utf-8").strip()
        except OSError: where = ""
        s["cloud" if where == "remote" else "local"].append(i["number"])
    return s

def _rate(run, seen=None):
    rc, out = run(["gh", "api", "rate_limit"])                         # free: does not count against the limit
    if seen is not None: seen[:] = [rc, out]
    try:
        res = json.loads(out)["resources"] if rc == 0 else {}
        return {k: [res[k]["remaining"], res[k]["limit"]] for k in ("graphql", "core") if k in res}
    except (ValueError, KeyError, TypeError): return {}

# #1610: >0 while this thread is on the merge path (ci_integrate, merge_block): slow mode never holds those reads (per thread:
# a lane thread waiting for CI must not lift slow mode for the other threads; survives a module reload)
_MERGE = globals().get("_MERGE") or threading.local()
def in_merge_reads(): return getattr(_MERGE, "n", 0) > 0
@contextmanager
def merge_reads():
    _MERGE.n = getattr(_MERGE, "n", 0) + 1
    try: yield
    finally: _MERGE.n -= 1

_FAIL = threading.local()      # #5685: .last = (rc, text) of this thread's last failed gh call since the caller set it to None

def note_fail(is_gh, rc, out):
    """#5685: remember a failed gh call, so a tool can name the real reason of its failed read (card_now). -> out, unchanged."""
    if is_gh and rc: _FAIL.last = (rc, out)
    return out

def last_fail(clear=False):
    got = getattr(_FAIL, "last", None)
    if clear: _FAIL.last = None
    return got

def read_allowed(cmd, who="app", now=None):
    """#1104/#1610: the budget guard of one gh call: (True, '') or (False, why). Writes, the cache refresh and the free rate_limit
    read are never slowed; a merge-path read (merge_reads) only by the critical rule."""
    if is_write(cmd) or _refreshing or cmd[1:3] == ["api", "rate_limit"]: return True, ""
    if getattr(_TICK, "use_it", False): return True, ""      # #2282: the launch read of the use-it window is never held by the budget guard (the window is the last hours before the budget is lost)
    if resource_of(cmd) == "core" and is_limited(who, now, "graphql") and not is_limited(who, now, "core"): return True, ""   # #2270: an empty GraphQL budget never holds a REST read
    return budget.allow(caller_of(cmd).split(":")[0], who, now, merge_path=in_merge_reads(), path="graphql" if resource_of(cmd) == "graphql" else endpoint_of(cmd))   # #5758: the budget group of this address
_refreshing = False     # #1104: refresh() is the only source of a fresh budget reading: the guard never refuses it

def refresh(run, now=None, run_owner=None, clock=None) -> GhCache:
    """#3459: also times every call (LIVE names the call in progress; the slowest one is the cause when the refresh was slow) and logs the refresh in gh_refresh.log."""
    global _refreshing
    clock = clock or time.monotonic
    box = {"n": 0, "s": 0.0, "call": ""}
    def timed(f):
        if f is None: return None
        def g(cmd):
            LIVE.update(call=" ".join(str(x) for x in cmd[1:4]), at=time.time()); t = clock()
            try: return f(cmd)
            finally:
                d = clock() - t; box["n"] += 1
                if d > box["s"]: box["s"], box["call"] = d, LIVE.get("call", "")
        return g
    _refreshing = True
    t0 = clock(); prev_ts = (load() or {}).get("ts", 0)
    try:
        c = _refresh(timed(run), now, timed(run_owner))
        dur = clock() - t0
        n = time.time() if now is None else now
        note_refresh(n, dur, int(n - prev_ts) if prev_ts else "-", f"SLOW {box['call']} {box['s']:.0f}s ({box['n']} calls)" if dur > SLOW_S else "")
        return c
    finally: _refreshing = False; LIVE.clear()

def _closed_history(first, next_page, open_nums, now):
    """Prove coverage using only the contiguous UPDATED_AT prefix of this refresh."""
    total = first.get("totalCount")
    cutoff = datetime.datetime.fromtimestamp(now - 7 * 86400, datetime.timezone.utc)
    issues, numbers, cursors = [], set(), set()
    page, oldest = first, None
    for _ in range(CLOSED_HISTORY_PAGES):
        if not isinstance(page, dict):
            return None, None
        nodes, info = page.get("nodes"), page.get("pageInfo") or {}
        more = info.get("hasNextPage")
        if (not isinstance(total, int) or page.get("totalCount") != total
                or not isinstance(nodes, list) or not isinstance(more, bool)
                or len(nodes) != min(100, total - len(issues))
                or more != (len(issues) + len(nodes) < total)):
            return None, None
        for node in nodes:
            try:
                n = node["number"]
                updated = datetime.datetime.fromisoformat(node["updatedAt"].replace("Z", "+00:00"))
                closed = datetime.datetime.fromisoformat(node["closedAt"].replace("Z", "+00:00"))
                if (updated.tzinfo is None or closed.tzinfo is None or n in numbers or n in open_nums
                        or closed > updated or (oldest is not None and updated > oldest)):
                    return None, None
            except (KeyError, TypeError, ValueError, AttributeError):
                return None, None
            oldest = updated
            numbers.add(n)
            issues.append(_flat(node))
        if not more:
            return issues, 0
        if oldest <= cutoff:
            return issues, oldest.timestamp()
        cursor = info.get("endCursor")
        if not cursor or cursor in cursors or len(cursors) == CLOSED_HISTORY_PAGES - 1:
            break
        cursors.add(cursor)
        page = next_page(cursor)
    return None, None


def _refresh(run, now=None, run_owner=None) -> GhCache:
    """The ONE reader (watchdog, once a minute). run(cmd) -> (rc, out). Writes and returns the cache; raises on a gh error (old cache stays).
    #363: run_owner (set when the GitHub App is on) reads the owner's own budget too -> c['rate_owner']."""
    now = time.time() if now is None else now
    _SEEN.update(parts={}, cost=0, extra=0)
    repo = _query(run, True)
    prev = load() or {}
    opn, cur = [_flat(i, issue=True) for i in _nn(repo["open"])], repo["open"]["pageInfo"]
    for _ in range(4):                                                  # > 100 open issues: next pages (issues only)
        if not cur.get("hasNextPage"): break
        page = _query(run, False, open_cur=cur["endCursor"], want_closed=False)["open"]
        opn += [_flat(i, issue=True) for i in _nn(page)]; cur = page["pageInfo"]
    open_nums = {i["number"] for i in opn}
    gated = gated_issues(opn)
    if gated:                                                           # #911: reaction users only where an owner gate reads them
        frag = _gated_comments(run, gated)
        for i in opn:
            f = frag.get(i["number"])
            if f and not f.get("_nocomments"):
                i["comments"] = f["comments"]; i.pop("_nocomments", None)
                if f.get("comments_cut"): i["comments_cut"] = True
                else: i.pop("comments_cut", None)
    refused = _refetch_comments(run, opn, prev.get("open"))             # #5802
    closed_pages = {}

    def closed_page(cursor):
        if cursor not in closed_pages:
            try:
                closed_pages[cursor] = _query(run, False, closed_cur=cursor, want_open=False).get("closed")
            except RuntimeError:
                closed_pages[cursor] = None
        return closed_pages[cursor]

    closed = merge_closed(prev.get("closed") or [], [_flat(i) for i in _nn(repo["closed"])], open_nums)
    total, ccur = repo["closed"].get("totalCount", len(closed)), repo["closed"]["pageInfo"]
    for _ in range(2):                                                  # first run: fill the closed list once (later: one page a minute)
        if len(closed) >= min(CLOSED_KEEP, total) or not ccur.get("hasNextPage"): break
        page = closed_page(ccur["endCursor"])
        if not page or not page.get("pageInfo"): break
        closed = merge_closed(closed, [_flat(i) for i in _nn(page)], open_nums); ccur = page["pageInfo"]
    history, covered_from = _closed_history(repo["closed"], closed_page, open_nums, now)
    refs = repo.get("refs") or {}
    c: GhCache = {"ts": now, "open": opn, "open_complete": not cur.get("hasNextPage"), "closed": closed, "closed_total": total,
         "prs": _heal([_flat(p) for p in _nn(repo.get("prs"))], prev.get("prs")), "open_prs": (repo.get("openPrs") or {}).get("totalCount", 0),
         "prs_complete": len((repo.get("prs") or {}).get("nodes") or []) < 100,
         "lanes": {n["name"]: (n.get("target") or {}).get("committedDate", "") for n in _nn(refs)},
         "lanes_complete": not (refs.get("pageInfo") or {}).get("hasNextPage"), "rate": dict(prev.get("rate") or {})}
    if history is not None:
        c["closed_history"] = history
        c["closed_covered_from"] = covered_from
    if GAME and repo.get("game"):                                       # #792: GAME's PRs ride in the same query; PR numbers are GAME's own (they restart at 1)
        g = repo["game"]; gn = _nn(g.get("prs")); gr = g.get("refs") or {}
        c["game"] = {"prs": _heal([_flat(p) for p in gn], (prev.get("game") or {}).get("prs")), "open_prs": (g.get("openPrs") or {}).get("totalCount", 0), "prs_complete": g.get("prs") is not None and len((g.get("prs") or {}).get("nodes") or []) < GAME_PRS,     # #3834: null nodes count (a refused part is a missing PR)
                     "lanes": {n["name"]: (n.get("target") or {}).get("committedDate", "") for n in _nn(gr)},
                     "lanes_complete": not (gr.get("pageInfo") or {}).get("hasNextPage")}
    elif GAME and prev.get("game"): c["game"] = prev["game"]            # #3834: the game query failed this minute: keep the last game section
    c["deploys"] = {REPO: deploys_of(repo)}                              # #815: deploy results of INFRA and GAME
    if GAME and repo.get("game"): c["deploys"][GAME] = deploys_of(repo["game"])
    elif GAME and (prev.get("deploys") or {}).get(GAME): c["deploys"][GAME] = prev["deploys"][GAME]
    c["deploy_runs"] = _deploy_runs(run, prev.get("deploy_runs"))          # #3725: conclusions of the deploy.yml runs (a cancelled run is not a deploy)
    c["rate"] = _rate(run) or c["rate"]
    budget.observe_rate(c["rate"], "app", now)                          # #1104: per-token budget for the guard
    if run_owner:
        got: list = []; c["rate_owner"] = _rate(run_owner, got) or dict(prev.get("rate_owner") or {})
        budget.log_login(budget.login_reading(*got), _sessions(opn), now)     # #6817: the same reading, no new call; unreadable is said, never the old numbers
    if run_owner: budget.observe_rate(c["rate_owner"], "owner", now)
    _save(c)
    note_refused(now, refused)                                           # #5802: also when nothing was refused: "how often" needs the total
    try: _index_step(run, closed, open_nums, total, now)                 # #5704: never fails the refresh
    except Exception: pass
    write_main_ci(repo, now)
    keep = [l for l in _lines(CALLS) if _ts_ok(l, now - KEEP_CALLS)]     # trim the logs (#726: garbage lines are dropped)
    try:
        CALLS.write_text("".join(x + "\n" for x in keep), encoding="utf-8")
        DIRTY.write_text("".join(x + "\n" for x in _lines(DIRTY)[-200:]), encoding="utf-8")
        PRLIST_LOG.write_text("".join(x + "\n" for x in _lines(PRLIST_LOG) if _ts_ok(x, now - KEEP_CALLS)), encoding="utf-8")
    except OSError: pass
    return c

# ---------- answers ----------
_FLAGS = {"--repo": "repo", "-R": "repo", "--state": "state", "-s": "state", "--label": "label", "-l": "label",
          "--limit": "limit", "-L": "limit", "--json": "json", "--head": "head", "-H": "head"}

def _parse(args):
    """gh flags -> dict, or None when a flag the cache cannot honour is present (--jq, --search, ...)."""
    o, pos, i = {"label": []}, [], 0
    while i < len(args):
        a = str(args[i])
        if a in _FLAGS and i + 1 < len(args):
            k = _FLAGS[a]
            if k == "label": o["label"].append(args[i + 1])
            else: o[k] = str(args[i + 1])
            i += 2
        elif a.startswith("-"): return None
        else: pos.append(a); i += 1
    o["pos"] = pos
    return o

def _pick(items, fields):
    out = []
    for it in items:
        if any(f not in it for f in fields) or ("comments" in fields and it.get("comments_cut")) or ("files" in fields and it.get("files_cut")) or ("commits" in fields and not it.get("commits")): return None      # #5892: a PR always has a commit: none = GitHub refused that part
        out.append({f: it[f] for f in fields})
    return out

def _issue_list(c: RepoCache, o) -> list[Task] | None:
    state, limit = o.get("state", "open").lower(), int(o.get("limit", 30))
    if state not in ("open", "closed", "all"): return None
    items = (c["open"] if state != "closed" else []) + (c["closed"] if state != "open" else [])
    items = sorted((i for i in items if all(l in [x["name"] for x in i.get("labels", [])] for l in o["label"])), key=lambda i: i["number"], reverse=True)
    complete = (state == "closed" or c.get("open_complete")) and (state == "open" or len(c["closed"]) >= c.get("closed_total", 0))
    return items[:limit] if complete or len(items) >= limit else None

def _pr_list(c: RepoCache, o) -> list[PullRequest] | None:
    state, limit = o.get("state", "open").lower(), int(o.get("limit", 30))
    if state not in ("open", "closed", "merged", "all"): return None
    items = [p for p in c["prs"] if (state == "all" or p.get("state", "").lower() == state)
             and (not o.get("head") or p.get("headRefName") == o["head"])
             and all(l in [x["name"] for x in p.get("labels", [])] for l in o["label"])]
    complete = c.get("prs_complete") or (state == "open" and sum(p.get("state") == "OPEN" for p in c["prs"]) >= c.get("open_prs", 0))
    return items[:limit] if complete or o.get("head") or len(items) >= limit else None   # --head lane/<n>: its PR is recent

def _section(c: GhCache, repo) -> RepoCache | None:
    """#792: the cached data of one repo: INFRA = the top level, GAME = c['game'] (PRs and lane refs only; no issues). None = not cached."""
    if repo == REPO: return c
    if GAME and repo == GAME and c.get("game"): return {**c["game"], "open": [], "closed": [], "open_complete": True, "closed_total": 0}
    return None

@contextmanager
def live_prs():
    """Watchdog decision reads bypass the shared PR snapshot and tick memo."""
    prev = getattr(_TICK, "live_prs", False), getattr(_TICK, "nomemo", False)
    _TICK.live_prs = _TICK.nomemo = True
    try:
        yield
    finally:
        _TICK.live_prs, _TICK.nomemo = prev


def _live_pr(cmd):
    return cmd[1] == "pr" and getattr(_TICK, "live_prs", False)


def answer(cmd, now=None, max_age=None):
    """(0, json text) when the cache can answer this read exactly enough, else None (-> real gh). max_age: #911 a staler cache is fine."""
    if len(cmd) < 3 or cmd[0] != "gh" or is_write(cmd) or _live_pr(cmd): return None
    now = time.time() if now is None else now
    c = _usable(now, max_age)
    if not c:
        st, age = freshness(now, max_age); note_stale(st, age, now)    # #1106: reported, never silently trusted or silently skipped
        return None
    dirty = _dirty_since(c["ts"])
    if cmd[1] == "api":
        m = re.fullmatch(r"repos/([^/]+/[^/]+)/branches/lane/(\d+)", str(cmd[2]))
        sec = _section(c, m[1]) if m else None
        if not m or sec is None or cmd[3:] != ["--jq", ".commit.commit.committer.date"]: return None
        key = m[2] if m[1] == REPO else "g:" + m[2]
        if {key, "*"} & dirty: return None
        if m[2] in sec.get("lanes", {}): return 0, sec["lanes"][m[2]] + "\n"
        return (1, "gh: Branch not found (HTTP 404)") if sec.get("lanes_complete") else None
    if cmd[1] not in ("issue", "pr") or cmd[2] not in ("list", "view"): return None
    o = _parse(cmd[3:])
    if o is None or "json" not in o: return None
    repo = o.get("repo", REPO)
    sec = _section(c, repo) if cmd[1] == "pr" or repo == REPO else None           # #792: GAME: PRs only (the backlog is INFRA)
    if sec is None: return None
    pre = "" if repo == REPO else "g:"                                           # dirty keys per (repo, number)
    c = sec
    fields = o["json"].split(",")
    if cmd[2] == "view":
        if len(o["pos"]) != 1 or not o["pos"][0].lstrip("#").isdigit(): return None
        n = int(o["pos"][0].lstrip("#"))
        if {pre + str(n), "*", "?"} & dirty: return None
        pool = c["prs"] if cmd[1] == "pr" else c["open"] + c["closed"]
        it = next((x for x in pool if x["number"] == n), None)
        got = _pick([it], fields) if it else None
        if got and _collapsed_red(got, fields): return None              # #4359: red -> a real read (it names the checks)
        return (0, json.dumps(got[0], ensure_ascii=False)) if got else None
    if o["pos"] or {"*", pre + "@" + cmd[1]} & dirty: return None     # #1246: a write drops only the lists of its kind and repo
    items = _issue_list(c, o) if cmd[1] == "issue" else _pr_list(c, o)
    got = _pick(items, fields) if items is not None else None
    if got and _collapsed_red(got, fields): return None                # #4359: a red PR in the list: real read, the checks have names
    if cmd[1] == "pr" and got == [] and o.get("head"): return None                       # #381: an empty PR list may be only a stale cache (a cloud worker's PR is no write of ours): ask GitHub
    return (0, json.dumps(got, ensure_ascii=False)) if got is not None else None

def pr_miss_reason(cmd, now=None):
    """#1248: why the cache did not answer this `gh pr ...` read: '' (it can), 'stale' (status file too old/missing), 'dirty' (a write since the
    refresh), 'flag', 'repo', 'checks' (no cached form), 'unknown-pr', 'empty' (an empty --head list: not trusted, #381), 'incomplete' (more PRs than the query holds), 'field:<names>' (the query lacks them)."""
    now = time.time() if now is None else now
    if answer(cmd, now) is not None: return ""
    c = _usable(now)
    if not c: return "stale"
    if cmd[2] not in ("list", "view"): return "checks" if cmd[2] == "checks" else "other"
    o = _parse(cmd[3:])
    if o is None or "json" not in o: return "flag"
    repo = o.get("repo", REPO); sec = _section(c, repo)
    if sec is None: return "repo"
    pre = "" if repo == REPO else "g:"; dirty = _dirty_since(c["ts"])
    fields = o["json"].split(",")
    if cmd[2] == "view":
        if len(o["pos"]) != 1 or not o["pos"][0].lstrip("#").isdigit(): return "flag"
        n = o["pos"][0].lstrip("#")
        if {pre + n, "*", "?"} & dirty: return "dirty"
        it = next((x for x in sec["prs"] if str(x["number"]) == n), None)
        if it is None: return "unknown-pr"
    else:
        if o["pos"]: return "flag"
        if {"*", pre + "@pr"} & dirty: return "dirty"
        _l = _pr_list(sec, o)
        if _l is None: return "incomplete"
        if _l == [] and o.get("head"): return "empty"      # note of PR #2136: the #381 bypass, named
        it = next(iter(sec["prs"]), None)
    miss = [f for f in fields if it is not None and f not in it]
    return "field:" + ",".join(miss) if miss else "other"

FRESH = None                  # #2289: set by runner.py: one `gh ...` read (through the cache, REST for the heavy PR fields) used to re-read a written PR
SNAP_MAX_DIRTY = 5            # more written PRs than this since the refresh: one real list is cheaper than that many views
_NEED = ("number", "state", "labels", "headRefName")   # what the list filters need from a freshly read PR

def snapshot_plan(cmd, now=None):
    """#2289: the ONE shared PR snapshot (c['prs']) serves every `gh pr list`, also right after a write: -> ([written PR numbers],) when the list can be built
    from the snapshot plus a fresh read of just those PRs, else None (-> the real list). Never for '*' (unknown write), 'new' (a created PR), a PR the
    snapshot does not hold, a stale snapshot, a flag the cache cannot honour, or more than SNAP_MAX_DIRTY written PRs."""
    if len(cmd) < 4 or cmd[0] != "gh" or cmd[1:3] != ["pr", "list"] or is_write(cmd): return None
    now = time.time() if now is None else now
    c = _usable(now)
    o = _parse(cmd[3:])
    if not c or o is None or "json" not in o or o["pos"]: return None
    repo = o.get("repo", REPO); sec = _section(c, repo)
    if sec is None: return None
    pre = "" if repo == REPO else "g:"
    dirty = _dirty_since(c["ts"])
    if "*" in dirty or pre + "new" in dirty: return None
    nums = sorted({int(x[len(pre) + 4:]) for x in dirty if x.startswith(pre + "#pr:") and x[len(pre) + 4:].isdigit()})   # PR writes only: an issue comment/label does not count
    if len(nums) > SNAP_MAX_DIRTY or any(n not in {p["number"] for p in sec["prs"]} for n in nums): return None
    return (nums,)

def snapshot_list(cmd, fetch, now=None):
    """#2289: (0, json) = the answer of `gh pr list` from the snapshot, the written PRs re-read fresh with fetch(cmd) (a `gh pr view`); None = ask GitHub."""
    plan = snapshot_plan(cmd, now)
    if plan is None: return None
    now = time.time() if now is None else now
    o = _parse(cmd[3:]); repo = o.get("repo", REPO); sec = dict(_section(load(), repo))
    fields = o["json"].split(",")
    want = ",".join(dict.fromkeys(list(fields) + list(_NEED)))
    prs = {p["number"]: p for p in sec["prs"]}
    for n in plan[0]:
        wl = want.split(",")
        if set(wl) <= pr_rest.LIGHT | pr_rest.HEAVY:                      # REST (`gh api repos/R/pulls/n`, conditional: a 304 is free) when it can build every field
            rc, out = pr_rest.view(str(n), repo, wl, fetch)
        else: rc, out = fetch(["gh", "pr", "view", str(n), "--json", want] + (["--repo", repo] if "repo" in o else []))
        try: fresh = json.loads(out) if rc == 0 else None
        except ValueError: fresh = None
        if not isinstance(fresh, dict) or fresh.get("number") != n: return None
        prs[n] = {**prs[n], **{k: v for k, v in fresh.items()}}
        if "comments" in fresh: prs[n].pop("comments_cut", None)
        if "files" in fresh: prs[n].pop("files_cut", None)
    sec["prs"] = [prs[p["number"]] for p in sec["prs"]]
    items = _pr_list(sec, o)
    got = _pick(items, fields) if items is not None else None
    return (0, json.dumps(got, ensure_ascii=False)) if got else None

def open_snapshot(now=None):
    """#5036: the open PRs and open issues of the cache for the watchdog's per-pass snapshot -> {"prs": {repo: [PR]}, "issues": [...], "written": {repo: {PR numbers
    written since the refresh}}}, or None when stale. A repo whose open PRs are not all cached is left out (unknown is never 'no PR'). The dicts are the caller's own;
    `comments_cut` marks a PR whose older comments are not cached."""
    now = time.time() if now is None else now
    c = _usable(now)
    if not c: return None
    dirty = _dirty_since(c["ts"])
    out = {"prs": {}, "written": {}, "issues": [dict(i) for i in c.get("open") or []]}
    for repo, pre in [(REPO, ""), *([(GAME, "g:")] if GAME else [])]:
        sec = _section(c, repo)
        if sec is None or "prs" not in sec: continue
        opn = [dict(p) for p in sec["prs"] if p.get("state") == "OPEN"]
        if not (sec.get("prs_complete") or len(opn) >= sec.get("open_prs", 0)): continue
        out["prs"][repo] = opn
        out["written"][repo] = {int(x[len(pre) + 4:]) for x in dirty if x.startswith(pre + "#pr:") and x[len(pre) + 4:].isdigit()}
    return out

def pr_list_report(t0, t1):
    """#2289: 'pr list calls/h: N (M/min) | by reader: ...' = the real `gh pr list` calls between t0 and t1 (before/after of the shared snapshot), from gh_calls.log."""
    by = {}
    for t, _w, caller, ep in _calls():
        if t0 <= t <= t1 and ep.split("@")[0] == "pr_list": r = caller.split(":")[0]; by[r] = by.get(r, 0) + 1
    n, hrs = sum(by.values()), max((t1 - t0) / 3600, 1e-9)
    return f"pr list calls/h: {round(n / hrs)} ({n} in {round((t1 - t0) / 60)} min)" + (" | by reader: " + ", ".join(f"{k} {v}" for k, v in sorted(by.items(), key=lambda x: (-x[1], x[0]))) if by else "")

PR_LIST_BEFORE = 1667         # real `gh pr list` calls/h before #2289 (issue #2271 research: watchdog 904 + runner 763)

def pr_list_line(now=None, hours=1.0):
    """#2289: the nightly PR-LIST line: real `gh pr list` calls/h of the last `hours` (the call log keeps 2 h) against PR_LIST_BEFORE; ALARM when the drop is under 90%."""
    now = time.time() if now is None else now
    by = {}
    for t, _w, caller, ep in _calls():
        if now - hours * 3600 <= t <= now and ep.split("@")[0] == "pr_list": by[caller.split(":")[0]] = by.get(caller.split(":")[0], 0) + 1
    n = round(sum(by.values()) / hours); drop = round(100 * (1 - n / PR_LIST_BEFORE))
    return f"PR-LIST: {n} calls/h (before {PR_LIST_BEFORE}/h, drop {drop}%)" + ("" if drop >= 90 else " ALARM drop under 90% (#2289)") + (" | " + ", ".join(f"{k} {v}" for k, v in sorted(by.items(), key=lambda x: (-x[1], x[0]))) if by else "")

def note_pr_miss(cmd, caller, now=None):
    """#1248: one MISS_LOG line for a PR read that goes to GitHub, with the reason. Never raises."""
    try:
        why = pr_miss_reason(cmd, now)
        if why: _append(MISS_LOG, f"{now if now is not None else time.time():.0f} {why} {caller}")
    except Exception: pass

def pr_miss_report(t0, t1):
    """#1248: 'reason n, ...' for the PR reads that went to GitHub between t0 and t1 (the cause of reads that stay), '' when none."""
    n = {}
    for l in _lines(MISS_LOG):
        p = l.split()
        try:
            if len(p) >= 2 and t0 <= float(p[0]) <= t1: n[p[1]] = n.get(p[1], 0) + 1
        except ValueError: pass
    return ", ".join(f"{k} {v}" for k, v in sorted(n.items(), key=lambda x: (-x[1], x[0])))

def pr_rollup(n, now=None, repo=None) -> str | None:
    """#911: the cached check rollup of PR n: 'SUCCESS'|'FAILURE'|'ERROR'|'PENDING'|'EXPECTED'|'' (no checks yet), None when the cache cannot tell
    (stale, PR missing, or a write touched it since the last refresh)."""
    now = time.time() if now is None else now
    c = _usable(now)
    sec = _section(c, repo or REPO) if c else None                     # #792: GAME PR 5 and INFRA PR 5 are two rollups
    if not c or sec is None or {("" if (repo or REPO) == REPO else "g:") + str(n), "*"} & _dirty_since(c["ts"]): return None
    p = next((x for x in sec["prs"] if x["number"] == n), None)
    if not p: return None
    r = p.get("statusCheckRollup") or []
    return (r[0].get("state") or "") if r else ""

def issue_over_cached(n, since, now=None) -> bool | None:
    """#234 from the cache: True/False when known, None when the cache cannot tell (-> the GraphQL check)."""
    now = time.time() if now is None else now
    c = _usable(now)
    if not c or {str(n), "*"} & _dirty_since(c["ts"]): return None
    if any(i["number"] == n for i in c["closed"]): return True
    if not any(i["number"] == n for i in c["open"]): return None
    fixes = re.compile(rf"\b(?:fix(?:es|ed)?|close[sd]?|resolve[sd]?)\s+#{n}(?!\d)", re.I)     # same as remote.fixes (#246); no import: no cycle
    return any(p.get("mergedAt") and p["mergedAt"] >= since and (p.get("headRefName") == f"lane/{n}" or fixes.search(p.get("body") or ""))
               for p in c["prs"])

# ---------- #1102: conditional requests (ETag / 304) ----------
_SPLIT = re.compile(r"\r?\n\r?\n")

def split_headers(out):
    """`gh api -i` output -> (status, {lower-case header: value}, body), or None when it does not start with an HTTP status line."""
    m = re.match(r"HTTP/\S+ (\d{3})", out or "")
    if not m: return None
    parts = _SPLIT.split(out, 1)
    head, body = parts[0], parts[1] if len(parts) > 1 else ""
    hs = {}
    for l in head.splitlines()[1:]:
        k, _, v = l.partition(":"); hs[k.strip().lower()] = v.strip()
    return int(m[1]), hs, body

def cond_plan(cmd):
    """(path, paginate, jq) when cmd is a plain REST GET read that may be conditional: `gh api <repos|user|orgs path> [--jq X] [--paginate] [-X GET]` and
    nothing else (no fields, -i, -H, --input, --cache, graphql, rate_limit); else None."""
    if len(cmd) < 3 or cmd[0] != "gh" or cmd[1] != "api" or is_write(cmd): return None
    path, pag, jq, i, a = None, False, None, 0, cmd[2:]
    while i < len(a):
        x = a[i]
        if x in ("--jq", "-q") and i + 1 < len(a): jq = a[i + 1]; i += 2
        elif x == "--paginate": pag = True; i += 1
        elif x in ("-X", "--method") and i + 1 < len(a) and a[i + 1].upper() == "GET": i += 2
        elif x.startswith("-") or path is not None: return None
        else: path = x; i += 1
    if not path or not re.match(r"/?(repos|user|orgs)/", path) or (pag and re.search(r"[?&]page=", path)): return None
    return path, pag, jq

def _etag_path(who, cmd, page):
    return ETAGS / (hashlib.sha1(json.dumps([who, list(cmd), page]).encode("utf-8")).hexdigest() + ".json")

def _etag_load(f, now=None):
    """The stored {etag, out} of one request, or None (missing, broken, too old, not what we wrote)."""
    try: d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError): return None
    now = time.time() if now is None else now
    if not (isinstance(d, dict) and isinstance(d.get("etag"), str) and d["etag"] and isinstance(d.get("out"), str) and isinstance(d.get("ts"), (int, float))): return None
    if rl_error(d["out"]): _etag_drop(f); return None                   # #1240: a stored rate-limit error is purged, the read goes out plain
    return d if now - d["ts"] <= ETAG_MAX_AGE else None

def _full_page(body):
    """True when a last page may be exactly full (>= 100 items: a 101st item would start page 2 without changing this page's body)."""
    try: v = json.loads(body)
    except ValueError: return sum(1 for l in body.splitlines() if l.strip()) >= 100      # a --jq output: one line per item
    return isinstance(v, list) and len(v) >= 100

def purge_rate_limited():
    """#1240: delete every stored answer that is a rate-limit error (the watchdog runs it each cache tick); returns how many."""
    n = 0
    try: files = list(ETAGS.glob("*.json"))
    except OSError: return 0
    for f in files:
        try:
            if f.stat().st_size > ETAG_ERR_MAX: continue                # #5758: too big to be an error answer; the store holds thousands of files
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError): continue
        if isinstance(d, dict) and rl_error(d.get("out")): _etag_drop(f); n += 1
    return n

def _etag_store(f, etag, out, now=None, nxt=False):
    """nxt: this page had a Link rel=next (a 304 carries no Link: the stored flag tells whether to go on)."""
    if rl_error(out): return                                            # #1240: an error answer is never a normal cached result
    try:
        ETAGS.mkdir(parents=True, exist_ok=True)
        AW.write_text(f, json.dumps({"etag": etag, "out": out, "next": bool(nxt), "ts": time.time() if now is None else now}))
        _etag_prune()
    except OSError: pass

def _etag_prune():
    """#5758: drop the least recently used files above ETAG_KEEP; at most once per ETAG_PRUNE_S for all processes (the stamp file)."""
    stamp = ETAGS / "pruned"
    try:
        if 0 <= time.time() - stamp.stat().st_mtime < ETAG_PRUNE_S: return
    except OSError: pass
    stamp.touch()
    ages = []
    for f in ETAGS.glob("*.json"):
        try: ages.append((f.stat().st_mtime, f))
        except OSError: pass                                            # another process dropped it
    for _, old in sorted(ages)[:-ETAG_KEEP]: _etag_drop(old)

def _etag_used(f):
    """#5758: a 304 keeps the file: its mtime is its last use (its age limit reads the `ts` inside)."""
    try: os.utime(f)
    except OSError: pass

def _etag_drop(f):
    try: f.unlink(missing_ok=True)
    except OSError: pass

def _join_pages(bodies, jq):
    """The pages of a paged read as gh --paginate prints them: JSON arrays become ONE array, --jq outputs are joined as they are."""
    if len(bodies) == 1: return bodies[0]
    if not jq and all(b.strip().startswith("[") and b.strip().endswith("]") for b in bodies):
        return "[" + ",".join(x for x in (b.strip()[1:-1].strip() for b in bodies) if x) + "]"
    return "".join(bodies)

def _page_cmd(path, pag, jq, page, etag):
    a = ["gh", "api", "-i"] + ([] if etag is None else ["-H", f"If-None-Match: {etag}"])
    if jq is not None: a += ["--jq", jq]
    if not pag: return a + [path]
    if "per_page=" not in path: path += ("&" if "?" in path else "?") + "per_page=100"       # what gh --paginate does
    return a + [path + (f"&page={page}" if page > 1 else "")]

def cond_run(cmd, plan, who, fn, now=None, caller=None):
    """One conditional READ of `cmd` as identity `who`: fn() runs the real gh (it reads cmd when it runs; cmd is changed in place for the call and put back).
    Returns (rc, out) like the plain read: the answer without headers; a 304 gives the stored answer. Every request is logged (a 304 as such)."""
    path, pag, jq = plan
    orig, caller = list(cmd), caller or caller_of(cmd)
    ep, pages, page = endpoint_of(orig), [], 1
    try:
        while page <= (ETAG_PAGES if pag else 1):
            f = _etag_path(who, orig, page)
            ent = _etag_load(f, now)
            for plain in ((False, True) if ent else (True,)):                 # a condition that fails is tried again without it
                use = None if plain else ent
                cmd[:] = _page_cmd(path, pag, jq, page, use["etag"] if use else None)
                rc, out = fn()
                sp = split_headers(out)
                st, hs, body = sp if sp else (0, {}, out)
                hd = budget.parse_headers(out) if sp else None                # #1104: the headers of every answer carry the free budget reading
                if hd: budget.observe(who, *hd, now=now, reset=budget.header_reset(out), path=ep)
                if st == 304 and use:
                    again = _etag_load(f, now)                                # the stored copy must still be there and whole
                    if again and again["etag"] == use["etag"]:
                        note_call(now, who, caller, ep, "304"); _etag_used(f)
                        got = (0, again["out"], {"link": 'rel="next"' if again.get("next") else ""}); break
                    note_call(now, who, caller, ep); continue                 # gone / broken: read again, plain
                note_call(now, who, caller, ep)
                if rc == 0 and rl_error(body): rc = 1                       # #1240: a rate-limit error body is an error (marks limited), never data
                if rc == 0 and st == 200:
                    et = hs.get("etag")
                    nxt = 'rel="next"' in hs.get("link", "")
                    if et and len(body) <= ETAG_MAX_BODY and (nxt or not pag or not _full_page(body)): _etag_store(f, et, body, now, nxt)
                    else: _etag_drop(f)
                    got = (0, body, hs); break
                _etag_drop(f)
                if use and rc != 124 and not refused(out): continue      # an error answer to a condition: ask again without it
                got = (rc, body if sp else out, hs); break
            else:
                got = (rc, body if sp else out, hs)
            if got[0]: return got[0], got[1]
            pages.append(got[1])
            if not pag or 'rel="next"' not in (got[2] or {}).get("link", ""): break
            page += 1
        return 0, _join_pages(pages, jq)
    finally: cmd[:] = orig

def rest_issue(cmd, raw, now=None, sleep=None, alt=None, who="app"):
    """#2290: `gh issue view|list|edit` and `gh label create` as REST calls (issue_rest): each REST call goes through call() again, so a repeated read
    is a conditional request (a 304 is free) and a write marks its issue dirty. None = REST cannot do this call: the caller sends the old gh call."""
    orig = list(cmd)
    def sub(c):
        cmd[:] = c
        try: return call(cmd, raw, now, sleep, alt, who)
        finally: cmd[:] = orig
    w = is_write(cmd)
    _SUB.on = w
    try: r = (issue_rest.write if w else issue_rest.read)(orig, sub, REPO)
    finally: _SUB.on = False; cmd[:] = orig
    if w and r is not None and r[0] == 0: _mark_write(orig, now)
    return r

def rest_pr_read(cmd, raw, now=None, sleep=None, alt=None, who="app"):
    """#2438: `gh pr view|list` as REST calls (pr_read), each through call() again (ETag). None = REST cannot do it; a failed REST read is returned as it is."""
    orig = list(cmd)
    def sub(c):
        cmd[:] = c
        try: return call(cmd, raw, now, sleep, alt, who)
        finally: cmd[:] = orig
    _SUB.on = False      # a read: never the write flag of an enclosing rest_issue
    try: return pr_read.read(orig, sub, REPO)
    finally: _SUB.on = False; cmd[:] = orig

# #3949: inside a watchdog tick the same read (same argv, same identity) is answered from memory for MEMO_S seconds: the ticks asked the same PR/issue
# questions again and again, each one a new gh process (about 2,800 in 30 min on a loaded PC). Only successful reads; a write drops the reads it can change (memo_drop_for, #4587); a step that
# sits on the merge path (or the cache refresh itself) sets _TICK.nomemo and always reads live. Outside a tick (cap unset) nothing is memoised,
# except inside pass_memo (#5417): one runner pass asked the same PR lists about 195 times in 150 s and its start checks ran out of time.
MEMO_S = 90
MEMO_MAX = 5000     # #4587: a pass reads hundreds of items; the old 500 cap wiped the fresh reads of the same pass
_MEMO: dict[Any, Any]
_MEMO, _MEMO_LOCK = {}, threading.Lock()

def memo_clear():
    with _MEMO_LOCK: _MEMO.clear()

@contextmanager
def pass_memo():
    """#5417: inside (this thread), one runner pass reads the same thing once, by the tick's memo rules (MEMO_S, writes drop, _TICK.nomemo reads live).
    Starts empty. Other threads (a run started by the pass) keep reading live."""
    prev = getattr(_TICK, "memo", False); memo_clear(); _TICK.memo = True
    try: yield
    finally: _TICK.memo = prev

@contextmanager
def pass_thread():
    """#5504: a helper thread of a runner pass: it reads into the pass's memo (never clears it) and never waits for a rate limit."""
    prev = getattr(_TICK, "memo", False), getattr(_TICK, "nowait", False)
    _TICK.memo = _TICK.nowait = True
    try: yield
    finally: _TICK.memo, _TICK.nowait = prev

def _memo_item(cmd):
    """#4587: the one issue/PR number a memoised READ is about ('7'), or None (a list, search, graphql or any other read)."""
    if len(cmd) > 3 and cmd[1] in ("issue", "pr") and cmd[2] in ("view", "checks", "diff"): t = write_target(cmd)
    elif len(cmd) > 2 and cmd[1] == "api" and "graphql" not in cmd and re.search(r"/(?:issues|pulls)/\d+(?:/|$)", str(cmd[2])): t = write_target(cmd)
    else: return None
    t = t.removeprefix("g:")
    return t if t.isdigit() else None

def memo_drop_for(cmd):
    """#4587: a write drops only the memo reads it can change (as the disk cache's dirty keys do, #1246): the reads of its own number and every
    non-item read (lists, search, graphql). A write with no single known number, or a merge (it also closes the issues it fixes), drops all.
    Before, ANY write of any thread wiped every step's reads, so one pass re-read the same PRs again and again (conflicts_tick: 89 calls, 0 memo hits)."""
    wt = write_target(cmd).removeprefix("g:")
    merge = (len(cmd) > 2 and cmd[1] == "pr" and cmd[2] == "merge") or any(re.search(r"/pulls/\d+/merge$", str(a)) for a in cmd)
    if merge or not (wt.isdigit() or wt == "new"): return memo_clear()
    with _MEMO_LOCK:
        for key in [k for k in _MEMO if _memo_item(k[0]) in (None, wt)]: _MEMO.pop(key, None)

def _tick_count(kind):
    c = getattr(_TICK, "count", None)
    if c is not None:
        with _WAITS_LOCK: c[kind] = c.get(kind, 0) + 1      # #5785: worker threads share one count

def call(cmd, raw, now=None, sleep=None, alt=None, who="app"):
    """#3949: the memo around _call (see MEMO_S)."""
    if not cmd or cmd[0] != "gh": return raw()
    if is_write(cmd):
        try: return _call(cmd, raw, now, sleep, alt, who)
        finally: memo_drop_for(cmd)      # #4587: only what this write can change
    if not memo_on() or cmd[1:3] == ["api", "rate_limit"]: return _call(cmd, raw, now, sleep, alt, who)
    return memoed((tuple(map(str, cmd)), who), lambda: _call(cmd, raw, now, sleep, alt, who), now)

def memo_on():
    """True inside a watchdog tick or a runner pass (this thread), unless the step reads live (_TICK.nomemo)."""
    return bool(tick_cap() or getattr(_TICK, "memo", False)) and not getattr(_TICK, "nomemo", False)

def memoed(key, read, now=None):
    """read() -> (rc, out), answered from the memo for MEMO_S s where memo_on(). key = (argv, identity); also for a non-gh read (#5417: git ls-remote)."""
    if not memo_on(): return read()
    t = time.time() if now is None else now
    with _MEMO_LOCK: hit = _MEMO.get(key)
    if hit and t - hit[0] < MEMO_S and t >= hit[0]:
        _tick_count("memo"); return hit[1]
    res = read()
    if res[0] == 0:
        with _MEMO_LOCK:
            if len(_MEMO) > 500:                 # #4587: prune answers too old to use; a full clear only past MEMO_MAX
                for k in [k for k, v in _MEMO.items() if not (0 <= t - v[0] < MEMO_S)]: _MEMO.pop(k, None)
                if len(_MEMO) > MEMO_MAX: _MEMO.clear()
            _MEMO[key] = (t, res)
    return res

def _call(cmd, raw, now=None, sleep=None, alt=None, who="app"):
    """The one gh entry point: cache first for reads; real calls counted; writes mark dirty.
    #469: alt() = the same call as the other identity. A rate limit switches to it at once (no sleep); both limited -> BOTH_WAIT, retry.
    No alt (one identity): the old Retry-After / 60 s wait. Inside quick(): all waiting stays within its deadline."""
    if not cmd or cmd[0] != "gh": return raw()
    hit = answer(cmd, now)
    if hit: return hit
    if FRESH and not _live_pr(cmd) and cmd[1:3] == ["pr", "list"] and (hit := snapshot_list(cmd, FRESH, now)): return hit   # #2289: the shared snapshot after a write
    if cmd[1] in ("issue", "label") and (hit := rest_issue(cmd, raw, now, sleep, alt, who)) is not None: return hit   # #2290: REST (ETag) instead of GraphQL
    if repo := _open_list_repo(cmd):                             # #5777: one copy of the open PR list for every reader
        return shared_open_list(cmd, repo, lambda: _send(cmd, raw, now, sleep, alt, who), now)
    return _send(cmd, raw, now, sleep, alt, who)

def _send(cmd, raw, now, sleep, alt, who):
    """_call past the caches: the budget guard, the identities and the real call."""
    res = resource_of(cmd)                                       # #2270: a GraphQL refusal does not block REST (and the other way round)
    if alt and who == "app" and not is_write(cmd) and is_limited("app", now, res):
        hit = answer(cmd, now, max_age=STALE_LIMITED)            # the app is limited: a cache up to 10 min old first (free), then the owner login / the reset
        if hit: return hit
    if cmd[1] == "pr" and not is_write(cmd) and (hit := rest_pr_read(cmd, raw, now, sleep, alt, who)) is not None: return hit   # #2438: PR reads by REST too
    late = None
    if alt and who == "app" and not owner_allowed(cmd, now):     # #911: the owner login stays free for the sessions
        late = alt if (not is_write(cmd) and res == "graphql") else None   # #2270: ... until the app's GraphQL refuses a read: then the owner login answers at once
        alt = None
        if limited_for("app", cmd, now):
            hit = answer(cmd, now, max_age=STALE_LIMITED)        # the app is limited: a cache up to 10 min old, else wait for the reset
            if hit: return hit
    ids = [(who, raw)] + ([(OTHER.get(who, "owner"), alt)] if alt else [])
    if alt and limited_for(ids[0][0], cmd) and not limited_for(ids[1][0], cmd): ids.reverse()   # the free budget first (reads and writes)
    if not waiting_allowed():                                    # #911: a pass: only a free identity, one try, no sleep
        ids = [x for x in ids if not limited_for(x[0], cmd, now)]
        if not ids: return 1, "API rate limit exceeded: limited until the reset, the pass does not wait (#911)"
    caller = caller_of(cmd)
    if len(cmd) > 2 and cmd[1] == "pr" and not is_write(cmd): note_pr_miss(cmd, caller, now)   # #1248
    ok, why = read_allowed(cmd, who, now)                        # #1104: budget guard (slow < 40%, only merger/canary < 20%)
    if not ok: return 1, why
    if budget.log_due(now):                                      # #1104: one rate-log line per 5 min; #5696: the whole call log is parsed only for it
        counted, saved = _parse_calls()
        if budget.log_line(counted, now, saved=saved): gql_alarm(now, calls=counted)   # #2291; #1102: 304 answers apart
    plan = cond_plan(cmd) if cmd[1:3] != ["api", "rate_limit"] else None   # #1102: a plain REST read is a conditional request
    tries = 1 if tick_cap() or not waiting_allowed() else TRIES
    rc, out = 1, ""
    for k in range(tries):
        for j, (name, fn) in enumerate(ids):
            if plan: rc, out = cond_run(cmd, plan, name, fn, now, caller)
            else: note_call(now, name, caller, endpoint_of(cmd)); rc, out = fn()
            hd = budget.parse_headers(out) if out[:5] == "HTTP/" else None   # #1104: `gh api -i` answers carry the headers
            if hd: budget.observe(name, *hd, now=now, reset=budget.header_reset(out), path=endpoint_of(cmd))
            if rc == 0 or not refused(out): break
            mark_limited(name, out, now, res, caller)
            if j + 1 == len(ids) and late and name == "app" and (owner_pct() is None or owner_pct() > OWNER_MIN_PCT) and not is_limited("owner", now, res):
                ids.append(("owner", late)); late = None
            if j + 1 < len(ids): _switch_log(name, ids[j + 1][0])
        else:
            if k == tries - 1: break
            w, left = (BOTH_WAIT if alt else wait_s(out)), quick_left()
            if left is not None:
                if left <= 0: break
                w = min(w, left)
            (sleep or time.sleep)(w)
            continue
        break
    if is_write(cmd) and not getattr(_SUB, "on", False): _mark_write(cmd, now)
    return rc, out

_SUB = threading.local()      # #2290: set while rest_issue sends the REST calls of ONE `gh issue edit`: the original command marks, once, with its own kind

def _mark_write(cmd, now=None):
    wt = write_target(cmd)
    if wt: mark_dirty(wt, None if now is None else now + 0.5, None if wt == "*" else write_kind(cmd), "g:" if wt.startswith("g:") or (GAME and any(GAME in str(a) for a in cmd)) else "")

# ---------- #5777: unchanged data is not asked again ----------
LISTS = RUNS / "gh_lists"      # file / commit / comment lists of a PR or issue, and the shared open PR lists
LISTS_KEEP = 5000              # files kept (oldest dropped when a new one is written)
COMMENTS_KEEP = 600            # s: an edited comment changes neither the count nor (surely) updatedAt: comment lists are read again after this
OPEN_LIST_S = 25               # s: one copy of an open PR list answers the runner, the watchdog and the remote pass
PRLIST_LOG = RUNS / "gh_prlist.log"   # one line per open PR list read: "<ts> github|shared|fresh <caller> <path>"

def fresh_needed():
    """True for a read that must ask GitHub: a merge gate (merge_reads, gate_read) or a step that reads live (_TICK.nomemo)."""
    return bool(in_merge_reads() or getattr(_TICK, "gate", False) or getattr(_TICK, "nomemo", False))

def _list_path(*parts): return LISTS / (parts[0] + "-" + hashlib.sha1(json.dumps(parts).encode("utf-8")).hexdigest() + ".json")

def _list_load(f):
    try: d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return d if isinstance(d, dict) and isinstance(d.get("ts"), (int, float)) else {}

def _list_save(f, d):
    try:
        LISTS.mkdir(parents=True, exist_ok=True)
        AW.write_text(f, json.dumps(d))
        files = sorted(LISTS.glob("*.json"), key=lambda x: x.stat().st_mtime)
        for old in files[:-LISTS_KEEP]: old.unlink(missing_ok=True)
    except OSError: pass

def kept(kind, repo, n, key, fetch, count=None, cap=None, max_age=None, covers=None):
    """The `kind` list of PR / issue n, kept on disk while `key` (head and base; or updatedAt and comment count) is the same: no request. fetch() reads it
    (it raises on a failed read, so nothing is stored). Stored only when whole: not empty, as long as `count` says (when known), below GitHub's `cap`.
    covers(items): False = the stored list lacks something, read again. A read a merge gate needs (fresh_needed) always asks."""
    if not all(key): return fetch()
    f = _list_path(kind, repo, int(n))
    if not fresh_needed():
        d = _list_load(f)
        if d.get("key") == list(key) and (max_age is None or time.time() - d["ts"] <= max_age) and (covers is None or covers(d["items"])):
            return d["items"]
    t = time.time()
    items = fetch()
    if items and isinstance(items, list) and (not isinstance(count, int) or len(items) == count) and (cap is None or len(items) < cap):
        _list_save(f, {"key": list(key), "ts": t, "items": items})
    return items

_OPEN_LIST = re.compile(r"/?repos/([^/]+/[^/]+)/pulls\?(?:[^ ]*&)?state=open(?:&|$)")

def _open_list_repo(cmd):
    """The repo when cmd is a plain REST read of an open PR list, else None."""
    plan = cond_plan(cmd)
    m = plan and _OPEN_LIST.match(plan[0])
    return m[1] if m and plan[2] is None else None

def _own_write_since(ts, repo, rows):
    """Did a write of ours since `ts` possibly change the open PR list `rows` of `repo`? A PR write, an unknown one, or an issue write on a listed number."""
    pre = "" if repo == REPO else "g:"
    dirty = _dirty_since(ts - 0.001)      # write times are kept to the millisecond
    return bool(dirty & ({"*", pre + "@pr", pre + "new"} | {f"{pre}#issue:{p.get('number')}" for p in rows}))

def _rows(out):
    try: v = json.loads(out)
    except ValueError: return None
    return v if isinstance(v, list) and all(isinstance(p, dict) for p in v) else None

def _whole(path, rows):
    """A list in one page. Pages of a longer list are not shared: copies of different ages can lose a PR between them."""
    arg = lambda k, d: int(m[1]) if (m := re.search(rf"[?&]{k}=(\d+)", path)) else d
    return arg("page", 1) == 1 and len(rows) < arg("per_page", 30)

def shared_open_list(cmd, repo, read, now=None):
    """read() -> (rc, out) of the open PR list `cmd`, answered from the one copy on disk for OPEN_LIST_S, keyed by the exact request."""
    path, f = cond_plan(cmd)[0], _list_path("open", list(map(str, cmd)))
    t = time.time() if now is None else now
    fresh = fresh_needed()
    d = {} if fresh else _list_load(f)
    hit = bool(d) and 0 <= t - d["ts"] < OPEN_LIST_S and not _own_write_since(d["ts"], repo, _rows(d["out"]) or [])
    _append(PRLIST_LOG, f"{t:.0f} {'fresh' if fresh else 'shared' if hit else 'github'} {caller_of(cmd)} {path}")
    if hit: return 0, d["out"]
    rc, out = read()
    rows = _rows(out) if rc == 0 else None
    if rows is not None and _whole(path, rows): _list_save(f, {"ts": t, "out": out})
    return rc, out

# ---------- dashboard ----------
def status_line(c, calls, now=None, by=None):
    now = time.time() if now is None else now
    per = f" ({' · '.join(f'{w} {n}' for w, n in sorted(by.items()))})" if by else ""     # #469: calls per identity
    hit = next((h for h in reversed(_limits().get("hits") or []) if now - 3600 <= h[0] <= now + 1), None)
    alarm = f"ALARM {hit[1]} hit the {hit[2]} rate limit {time.strftime('%H:%M', time.localtime(hit[0]))}" if hit else ""
    if not c: return f"GitHub: {calls} calls/min{per} · no cache yet (watchdog reads GitHub once a minute)" + (f" · {alarm}" if alarm else "")
    parts, low = [f"GitHub: {calls} calls/min{per}"], False
    ids = [("app ", c.get("rate") or {}), ("owner ", c["rate_owner"])] if c.get("rate_owner") else [("", c.get("rate") or {})]   # #363
    for who, rate in ids:
        lim_until = _limits().get("until") or {}
        until = lim_until.get(who.strip(), 0) if len(ids) > 1 else max(lim_until.values(), default=0)
        for k in ("graphql", "core"):
            if k in rate:
                rem, lim = rate[k]
                p = round(100 * rem / lim) if lim else 0
                if until > now:                                    # #911: GitHub's own "already exceeded" answer beats the cached reading
                    rem, p = 0, 0; parts.append(f"{who}{k} 0/{lim} (0%, limited until {time.strftime('%H:%M', time.localtime(until))} by GitHub's answer)")
                else: parts.append(f"{who}{k} {rem}/{lim} ({p}%)")
                low = low or p < ALARM_PCT
    age = int(now - c.get("ts", 0))
    parts.append(f"cache {age} s old")
    if low: parts.append(f"ALARM GitHub budget < {ALARM_PCT}%")
    fb = stale_report(now - 600, now)
    if age > MAX_AGE: parts.append("ALARM cache stale (is the watchdog running?)" + (f", reads fell back to plain gh in the last 10 min: {fb}" if fb else ""))
    if alarm: parts.append(alarm)
    return " · ".join(parts)

def console_reads(now=None):
    """#888: the batched reads of foreign repos (console_state.py, ONE per repo per 10 min, its own budget) of the last hour: 'console state reads N/h', '' when none were ever made."""
    now = time.time() if now is None else now
    try: st = json.loads((RUNS / "console_state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return ""
    return f"console state reads {len([t for t in st.get('reads', []) if now - t < 3600])}/h" if st.get("other") else ""

def dashboard_line(now=None):
    extra = console_reads(now)
    return status_line(load(), calls_per_min(now), now, calls_by(now)) + (" · " + extra if extra else "")

if __name__ == "__main__":     # python tools/runner/ghcache.py top [minutes]: gh calls per minute per identity and caller (#469)
    if sys.argv[1:2] == ["top"]:
        t = time.time(); print(top_report(t - 60 * int((sys.argv[2:3] or ["60"])[0]), t) or "no calls logged")
    elif sys.argv[1:2] == ["saved"]:        # #1102: counted and saved (304) calls per reader of the last N minutes
        t = time.time(); print(saved_report(t - 60 * int((sys.argv[2:3] or ["120"])[0]), t))
    elif sys.argv[1:2] == ["stale"]:        # #1106: reads that found the status file stale or missing, last N minutes
        t = time.time(); print(stale_report(t - 60 * int((sys.argv[2:3] or ["60"])[0]), t) or "none: the status file was always fresh")
    elif sys.argv[1:2] == ["graphql"]:      # #911: the GraphQL consumers of the last N minutes
        t = time.time(); print(graphql_report(t - 60 * int((sys.argv[2:3] or ["60"])[0]), t))
    elif sys.argv[1:2] == ["prlist"]:       # #2289: real `gh pr list` calls per hour of the last N minutes
        t = time.time(); print(pr_list_report(t - 60 * int((sys.argv[2:3] or ["60"])[0]), t))
    elif sys.argv[1:2] == ["age"]:          # #3459: the cache age (median, 90th percentile) over the last N hours (default 24), from gh_refresh.log
        t = time.time(); print(age_report(t - 3600 * float((sys.argv[2:3] or ["24"])[0]), t))
    elif sys.argv[1:2] == ["refused"]:      # #5802: the parts of the refresh GitHub refused in the last N minutes, and the points
        t = time.time(); print(refused_report(t - 60 * int((sys.argv[2:3] or ["60"])[0]), t))
    else: print(__doc__)
