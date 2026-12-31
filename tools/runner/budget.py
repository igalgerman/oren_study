"""#1104: GitHub budget guard. The remaining budget of each token (app / owner) is read from the rate-limit response headers
the free `gh api rate_limit` reading the cache refresh stores once a minute (and parse_headers of a `gh api -i` answer, if one is read);
ghcache.call() asks level() before a real READ. The refresh and `gh api rate_limit` are never refused (they are the only way to see the reset);
a reading older than STALE_S counts as unknown = normal.
  #1109: each background reader has a share (SHARES weights: the gap SLOW_GAP/weight); the merger/canary are exempt at every level.
  #1247: the `rateLimit{remaining limit resetAt}` of real GraphQL answers counts too (the lower value wins) and gives the retry time.
  >= 40% left: normal.  < 40%: 'slow' - a background reader makes at most one real read per SLOW_GAP s.
  < 20%: 'critical' - only the merger and the canary read (CRITICAL_OK); a background read is refused at once (rc 1, no gh call).
  #5758: both limits shrink with the time left to the token's REST reset (header x-ratelimit-reset, a fixed hour): 27% left with 15 min to go is on pace,
  not low (24 Dec: every pass from minute 30 of the hour failed at 'slow' while 11 lanes stood empty). Reset unknown = the full limits, as before.
  #5758: GitHub counts the REST reads of one token in several budgets by address, each with its own reset second (25 Dec 00:12: `pulls/<n>` had 56 left
  while `issues/<n>` had 2532). A header reading with its `path` (ghcache.endpoint_of) goes to the group of that reset, and a read is judged by the
  group its own path was last seen in (_groups / _paths; learned, no list). A path never seen, or a question without a path: the lowest group.
  Back to normal by itself when the reset raises the remaining budget. Writes are never slowed. No owner step.
Rate log: one line per 5 min in .runs/gh_rate.log: `ts level pct who=remaining/limit readers: name=n ...`, kept 14 days.
  #6817: beside it one line per reading of the OWNER login: `ts login core used=N limit=N reset=ts graphql used=... running local=N cloud=N`
  (`ts login unreadable running ...`); budget_watch.login_tick warns the orchestrator once an hour past half the limit."""
import atomic_io as AW
import json, os, re, time
import testguard
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
STATE, LOG = RUNS / "gh_budget.json", RUNS / "gh_rate.log"
SLOW_PCT, CRITICAL_PCT = 40, 20
SLOW_GAP = 30                       # s between two real reads of one background reader while slow
SHARES = {"runner": 10, "lanes": 10, "watchdog": 2}   # #5758: the runner starts the lanes: one read per 3 s (was 15 s: no pass got through); #1109: weight of a background reader's share while slow (default 1): its gap is SLOW_GAP / weight
CRITICAL_OK = {"merge", "merge_ok", "canary"}   # caller names (script stems) that still read below 20%
LOG_EVERY, KEEP_S = 300, 14 * 86400
RESET_MAX_AGE = 3600                # #4267: the reset time of a real answer stays good this long (it is a clock time, not a count), so a rate-limit hit still waits for the real reset
GQL_MAX_AGE = 150                   # #2095: a real GraphQL answer's reading older than this is stale (the refresh makes a new one every minute)
GQL_ROOM_PCT = 50                   # #5758: single PR reads leave GraphQL below this: the rest stays for the shared refresh
WINDOW_S, MIN_SHARE = 3600, 0.15     # #5758: the REST hour; the limits never shrink below this part of themselves
GROUP_S, PATH_KEEP_S = 2, 86400     # #5758: resets this close are one group (GitHub's answers differ by 1 s); a path not read for a day is forgotten
FRESH_S = 300                       # #5758: this long after its budget's reset a path counts as having a new one, unless an answer says otherwise
STALE_S = 3600                      # a reading older than this is unknown (the refresh stores a new one every minute)

def parse_headers(text):
    """`gh api -i` output -> (remaining, limit) from x-ratelimit-remaining / x-ratelimit-limit, or None."""
    rem = re.search(r"^x-ratelimit-remaining:\s*(\d+)", text or "", re.I | re.M)
    lim = re.search(r"^x-ratelimit-limit:\s*(\d+)", text or "", re.I | re.M)
    return (int(rem[1]), int(lim[1])) if rem and lim and int(lim[1]) else None

def header_reset(text):
    """#5758: `gh api -i` output -> epoch s of x-ratelimit-reset of the core (REST) pool, or None."""
    res = re.search(r"^x-ratelimit-resource:\s*(\w+)", text or "", re.I | re.M); at = re.search(r"^x-ratelimit-reset:\s*(\d+)", text or "", re.I | re.M)
    return int(at[1]) if at and (not res or res[1].lower() == "core") else None

def _load():
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def _save(d):
    try:
        RUNS.mkdir(parents=True, exist_ok=True)
        AW.write_text(STATE, json.dumps(d))
    except OSError: pass

def _group_key(groups, reset):
    """#5758: the key of the known group with this reset (within GROUP_S), else a new one. Keys are strings (JSON)."""
    return next((k for k in groups if abs(int(k) - int(reset)) <= GROUP_S), str(int(reset)))

def _learn(d, who, path, reading, reset, now):
    """#5758: keep the reading in its group and note which group the path is in. Groups past their reset and paths unseen for a day go."""
    al = {k: v for k, v in ((d.get("_groups") or {}).get(who) or {}).items() if int(k) > now}
    ps = {k: v for k, v in ((d.get("_paths") or {}).get(who) or {}).items() if int(v) > now - PATH_KEEP_S}
    key = _group_key(al, reset); al[key] = reading; ps[path] = key
    d["_groups"] = {**(d.get("_groups") or {}), who: al}; d["_paths"] = {**(d.get("_paths") or {}), who: ps}

def observe(who, remaining, limit, now=None, pool="core", reset=None, path=None):
    """#5758: path = the address shape the REST header came from (its budget group). reset = the epoch s of the token's REST reset, kept until it passes. Store the newest reading of one token. #1610: `pool` = the resource it is from (a `gh api -i` REST header: core)."""
    d = _load(); d[who] = [int(remaining), int(limit), time.time() if now is None else now]
    d["_pool"] = {**(d.get("_pool") or {}), who: pool}
    pools = d.get("_pools") or {}; d["_pools"] = {**pools, who: {**(pools.get(who) or {}), pool: d[who]}}      # each pool's own last count, for _paced
    if reset: d["_reset"] = {**(d.get("_reset") or {}), who: reset}
    if reset and path and pool == "core": _learn(d, who, path, d[who], reset, d[who][2])
    _save(d)

def observe_rate(rate, who="app", now=None):
    """The cache refresh's {'graphql': [rem, lim], 'core': [rem, lim]}: every pool is kept, the lowest one last (it is the token's reading)."""
    items = [(k, v) for k, v in (rate or {}).items() if v and v[1]]
    for k, v in sorted(items, key=lambda kv: -kv[1][0] / kv[1][1]): observe(who, *v, now=now, pool=k)      # #1610: which resource (core / graphql) is the low one

def _readings(d):
    return {k: v for k, v in d.items() if not k.startswith("_")}

def observe_gql(who, remaining, limit, reset=None, now=None):
    """#1247: the `rateLimit{remaining limit resetAt}` of a REAL GraphQL answer (reset = epoch s). It is the truth for GraphQL: the REST
    rate_limit reading can disagree (86% there while the App budget was empty), so pct() takes the lower of the two."""
    d = _load(); g = dict(d.get("_gql") or {}); g[who] = [int(remaining), int(limit), time.time() if now is None else now, reset]; d["_gql"] = g; _save(d)

def _gql(d, who, now, max_age=None):
    """Fresh real-GraphQL readings {token: [remaining, limit, ts, reset]}; one older than STALE_S or past its own reset is unknown."""
    newer = {k: v[2] for k, v in _readings(d).items()}     # #2185: a newer rate_limit reading of the token (it carries the graphql pool too) is the live count: an older answer is stale
    return {k: v for k, v in (d.get("_gql") or {}).items() if (who is None or k == who) and v[1] and now - v[2] <= (GQL_MAX_AGE if max_age is None else max_age) and not (v[3] and now >= v[3])
            and v[2] >= newer.get(k, 0)}

def reset_at(who="app", now=None):
    """#1247: epoch s when the GraphQL budget of this token resets (from a real answer), or None."""
    now = time.time() if now is None else now
    v = _gql(_load(), who, now, RESET_MAX_AGE).get(who)
    return v[3] if v and v[3] and v[3] > now else None

def pct(who=None, now=None):
    """Percent left of one token, or the lowest of all known fresh readings; None = unknown."""
    now = time.time() if now is None else now
    d = _load()
    vals = [100 * v[0] / v[1] for k, v in _readings(d).items() if (who is None or k == who) and v[1] and now - v[2] <= STALE_S]
    vals += [100 * v[0] / v[1] for v in _gql(d, who, now).values()]       # #1247: the real GraphQL reading counts too
    return round(min(vals)) if vals else None

def _core_groups(d, who, now, path):
    """#5758: ({reset: reading} of the REST groups that count for this path, True when they replace the token's one core number)."""
    al = {k: v for k, v in ((d.get("_groups") or {}).get(who) or {}).items() if int(k) > now and v[1]}
    key = ((d.get("_paths") or {}).get(who) or {}).get(path) if path else None
    if key is None: return al, False                                                        # no path / never seen: the lowest of all
    if int(key) <= now: return ({}, True) if now - int(key) <= FRESH_S else (al, False)      # its hour is over: a new budget, the next answer says how much; no answer with a count since then (a plain read has no headers) = like a path never seen
    return {k: v for k, v in al.items() if k == key}, key in al

def _paced(who, now, path=None):
    """#5758: (percent left, pool name) of the lowest pool, each core count divided by the part of its hour that is left: 25% left with a quarter of
    the hour to go counts as 100%. Every pool of a token counts by itself (only core is scaled), so a low GraphQL pool never hides behind core.
    path: a REST read is judged by its own group (_core_groups), a GraphQL read by the GraphQL pools only."""
    d = _load(); low = []; gql = path == "graphql"
    pace = lambda left: max(MIN_SHARE, min(1.0, left / WINDOW_S)) if left > 0 else 1.0
    for k, v in _readings(d).items():
        if who is not None and k != who: continue
        groups, own = ({}, True) if gql else _core_groups(d, k, now, path)
        low += [(100 * g[0] / g[1] / pace(int(at) - now), f"{k}:core") for at, g in groups.items()]
        newest = (d.get("_pool") or {}).get(k) or "rest"
        for name, w in {**{n: x for n, x in ((d.get("_pools") or {}).get(k) or {}).items() if now - x[2] <= GQL_MAX_AGE}, newest: v}.items():
            if not w[1] or now - w[2] > STALE_S or (own and name in ("core", "rest")): continue
            share = pace(float((d.get("_reset") or {}).get(k) or 0) - now) if name == "core" else 1.0
            low.append((100 * w[0] / w[1] / share, f"{k}:{name}"))
    low += [(100 * v[0] / v[1], f"{k}:graphql-answer") for k, v in _gql(d, who, now).items()]
    p, name = min(low, default=(None, ""))
    return (None if p is None else round(p)), name

def level(who=None, now=None, path=None):
    p = _paced(who, time.time() if now is None else now, path)[0]
    return "normal" if p is None or p >= SLOW_PCT else "slow" if p >= CRITICAL_PCT else "critical"

def low_pool(who=None, now=None, path=None):
    """#5758: the pool that decided level() ('app:core'), '' when unknown. pool() is the one with the lowest raw count: late in the hour that can be another one."""
    return _paced(who, time.time() if now is None else now, path)[1]

def graphql_room(who="app", now=None):
    """#5758: True when a fresh reading says GraphQL still has GQL_ROOM_PCT or more: then a single PR is read there. Unknown = False (REST as before)."""
    now = time.time() if now is None else now
    d = _load(); g = (d.get("_gql") or {}).get(who)          # not _gql(): that drops an answer's count as soon as a newer CORE count comes (every second)
    if g and g[3] and now >= g[3]: g = None                 # past its own reset
    vals = [100 * v[0] / v[1] for v in (((d.get("_pools") or {}).get(who) or {}).get("graphql"), g) if v and v[1] and now - v[2] <= GQL_MAX_AGE]
    return bool(vals) and min(vals) >= GQL_ROOM_PCT

def gap(reader):
    """#1109: seconds between two real reads of this reader while slow: the shared SLOW_GAP split by the reader's weight."""
    return SLOW_GAP / SHARES.get(reader, 1)

def pool(who=None, now=None):
    """#1610: name of the pool with the lowest percent left: token + resource of the `gh api rate_limit` / header reading ('app:core',
    'app:graphql') or 'app:graphql-answer' for the rateLimit of a real GraphQL answer (#1247); '' when unknown."""
    now = time.time() if now is None else now
    d = _load(); best = None
    for k, v in _readings(d).items():
        if (who is None or k == who) and v[1] and now - v[2] <= STALE_S:
            p = 100 * v[0] / v[1]
            if best is None or p < best[0]: best = (p, f"{k}:{(d.get('_pool') or {}).get(k) or 'rest'}")
    for k, v in _gql(d, who, now).items():
        p = 100 * v[0] / v[1]
        if best is None or p < best[0]: best = (p, f"{k}:graphql-answer")    # the real GraphQL answer's rateLimit (#1247), apart from rate_limit's graphql
    return best[1] if best else ""

def allow(reader, who=None, now=None, merge_path=False, path=None):
    """May this reader make a real GitHub READ now? (True, '') or (False, why). Records the read when allowed.
    #5758: path = the address shape of the read (ghcache.endpoint_of): only its own budget group can hold it.
    #1610: merge_path=True (the merge guard's reads) is never held by slow mode, only the critical rule can stop it.
    The time of a reader's last slow-mode read is kept in gh_budget.json (`_last`), so one-shot scripts share the gap."""
    now = time.time() if now is None else now
    lv = level(who, now, path)
    if lv == "normal" or reader in CRITICAL_OK or (merge_path and lv == "slow"): return True, ""
    pl = low_pool(who, now, path)                             # the pool that refused, not the one with the lowest raw count
    if lv == "critical": return False, f"GitHub budget guard: under {CRITICAL_PCT}% left for the time to the reset ({pl}), only the merger and canary read until the reset"
    d = _load(); last = d.get("_last") or {}
    wait = gap(reader) - (now - last.get(reader, 0))
    if wait > 0: return False, f"GitHub budget guard: under {SLOW_PCT}% left for the time to the reset ({pl}), {reader} reads at most every {gap(reader):g} s, retry in {max(1, round(wait))} s"
    d["_last"] = {**last, reader: now}; _save(d)
    return True, ""

def readers_of(line):
    """One rate-log line -> {reader: calls} of the counted `readers:` group only (never the free `304:` group, #1102); {} when there is none."""
    out = {}
    for x in line.partition("readers:")[2].partition("304:")[0].split():
        k, _, v = x.partition("=")
        if v.isdigit(): out[k] = int(v)
    return out

def login_reading(rc, out):
    """#6817: one `gh api rate_limit` answer of the OWNER login -> {pool: [used, limit, reset epoch]} of core and graphql; None = unreadable."""
    try:
        res = json.loads(out)["resources"] if rc == 0 else {}
        pools = {k: [int(res[k].get("used", res[k]["limit"] - res[k]["remaining"])), int(res[k]["limit"]), int(res[k]["reset"])] for k in ("core", "graphql") if k in res}
    except (ValueError, KeyError, TypeError, AttributeError): return None
    return pools or None

def log_login(reading, sessions, now=None):
    """#6817: the login's own rate-log line, one per reading (ghcache refresh), and the reading budget_watch.login_tick warns from.
    sessions = {'local': [issue], 'cloud': [issue]}. The login's owner also runs sessions no factory log sees: this line is their only trace."""
    if testguard.active() and LOG.parent == HERE / ".runs": return
    now = time.time() if now is None else now
    d = _load(); d["_login"] = {"at": now, "pools": reading, "sessions": sessions}; _save(d)
    nums = " ".join(f"{k} used={u} limit={l} reset={r}" for k, (u, l, r) in (reading or {}).items()) or "unreadable"
    try:
        RUNS.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f: f.write(f"{now:.0f} login {nums} running local={len(sessions['local'])} cloud={len(sessions['cloud'])}\n")
    except OSError: pass

def login_last():
    """#6817: the newest stored reading of the login: {at, pools, sessions}; {} when there is none."""
    return _load().get("_login") or {}

def _last_app_line():
    """The time of the newest 5-minute line, from the end of the log only (the login's lines, #6817, are not one)."""
    with LOG.open("rb") as f:
        f.seek(max(0, f.seek(0, os.SEEK_END) - 8192))
        lines = f.read().decode("utf-8", "replace").splitlines()
    return next((float(l.split()[0]) for l in reversed(lines) if l.strip() and l.split()[1:2] != ["login"]), 0)

def log_due(now=None):
    """True when the next rate-log line is to be written: 5 min after the last one (#5696: the caller parses the call log only then). Never under a test on the LIVE .runs log."""
    if testguard.active() and LOG.parent == HERE / ".runs": return False
    try: last = _last_app_line()
    except (OSError, IndexError, ValueError): last = 0
    return (time.time() if now is None else now) - last >= LOG_EVERY

def log_line(calls, now=None, who=None, saved=None, prune_now=None):
    """Append one rate-log line at most every 5 min and drop lines older than 14 days of REAL time (#3420: `now` is only the line's own time;
    a fake or future `now` never trims the log, a line that cannot be read is kept; prune_now is for tests only).
    Under a test the LIVE .runs log is never touched (a test sets RUNNER_RUNS to a temp folder).
    calls = [(ts, who, caller, endpoint)] (ghcache._calls()). saved (#1102) = the same for the 304 answers: they are a separate group
    `304: reader=n`, never part of the counted `readers:` group. Returns the line written or None."""
    now = time.time() if now is None else now
    if not log_due(now): return None
    per = {}
    for t, _w, caller, _e in calls:
        if now - LOG_EVERY <= t <= now + 1: per[caller] = per.get(caller, 0) + 1
    d = _readings(_load())
    p = pct(who, now)
    sv = {}
    for t, _w, caller, _e in saved or ():
        if now - LOG_EVERY <= t <= now + 1: sv[caller] = sv.get(caller, 0) + 1
    line = (f"{now:.0f} {level(who, now)} {'?' if p is None else p}% pool={pool(who, now) or '?'} " + ",".join(f"{k}={v[0]}/{v[1]}" for k, v in sorted(d.items()))
            + " readers: " + (" ".join(f"{k}={n}" for k, n in sorted(per.items())) or "none")
            + (" 304: " + " ".join(f"{k}={n}" for k, n in sorted(sv.items())) if sv else ""))
    try:
        RUNS.mkdir(parents=True, exist_ok=True)
        cut = time.time() if prune_now is None else prune_now
        keep = [l for l in LOG.read_text(encoding="utf-8").splitlines() if _fresh(l, cut)] if LOG.exists() else []
        LOG.write_text("\n".join(keep + [line]) + "\n", encoding="utf-8")
    except OSError: return None
    return line

def _fresh(l, now):
    try: return now - float(l.split()[0]) <= KEEP_S
    except (IndexError, ValueError): return bool(l.strip())   # #3420: an odd line is kept, never silently dropped
