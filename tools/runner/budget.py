"""#1104: GitHub budget guard. The remaining budget of each token (app / owner) is read from the rate-limit response headers
(parse_headers; a `gh api -i` answer) and from the free rate_limit reading the cache refresh stores; ghcache.call() asks level() before a real READ.
  >= 40% left: normal.  < 40%: 'slow' - a background reader makes at most one real read per SLOW_GAP s.
  < 20%: 'critical' - only the merger and the canary read (CRITICAL_OK); a background read is refused at once (rc 1, no gh call).
  Back to normal by itself when the reset raises the remaining budget. Writes are never slowed. No owner step.
Rate log: one line per 5 min in .runs/gh_rate.log: `ts level pct who=remaining/limit readers: name=n ...`, kept 14 days."""
import json, os, re, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
STATE, LOG = RUNS / "gh_budget.json", RUNS / "gh_rate.log"
SLOW_PCT, CRITICAL_PCT = 40, 20
SLOW_GAP = 30                       # s between two real reads of one background reader while slow
CRITICAL_OK = {"merge", "merge_ok", "canary"}   # caller names (script stems) that still read below 20%
LOG_EVERY, KEEP_S = 300, 14 * 86400

def parse_headers(text):
    """`gh api -i` output -> (remaining, limit) from x-ratelimit-remaining / x-ratelimit-limit, or None."""
    rem = re.search(r"^x-ratelimit-remaining:\s*(\d+)", text or "", re.I | re.M)
    lim = re.search(r"^x-ratelimit-limit:\s*(\d+)", text or "", re.I | re.M)
    return (int(rem[1]), int(lim[1])) if rem and lim and int(lim[1]) else None

def _load():
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def _save(d):
    try:
        RUNS.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(f".{os.getpid()}.tmp"); tmp.write_text(json.dumps(d), encoding="utf-8"); os.replace(tmp, STATE)
    except OSError: pass

def observe(who, remaining, limit, now=None):
    """Store the newest reading of one token."""
    d = _load(); d[who] = [int(remaining), int(limit), time.time() if now is None else now]; _save(d)

def observe_rate(rate, who="app", now=None):
    """The cache refresh's {'graphql': [rem, lim], 'core': [rem, lim]}: the lower of the two counts."""
    pairs = [v for v in (rate or {}).values() if v and v[1]]
    if pairs: observe(who, *min(pairs, key=lambda v: v[0] / v[1]), now=now)

def pct(who=None):
    """Percent left of one token, or the lowest of all known; None = unknown."""
    d = _load()
    vals = [100 * v[0] / v[1] for k, v in d.items() if (who is None or k == who) and v[1]]
    return round(min(vals)) if vals else None

def level(who=None):
    p = pct(who)
    return "normal" if p is None or p >= SLOW_PCT else "slow" if p >= CRITICAL_PCT else "critical"

_last = {}      # reader -> time of its last real read while slow (per process)
def allow(reader, who=None, now=None):
    """May this reader make a real GitHub READ now? (True, '') or (False, why). Records the read when allowed."""
    now = time.time() if now is None else now
    lv = level(who)
    if lv == "normal" or reader in CRITICAL_OK: return True, ""
    if lv == "critical": return False, f"GitHub budget guard: under {CRITICAL_PCT}% left, only the merger and canary read until the reset"
    if now - _last.get(reader, 0) < SLOW_GAP: return False, f"GitHub budget guard: under {SLOW_PCT}% left, {reader} reads at most every {SLOW_GAP} s"
    _last[reader] = now
    return True, ""

def log_line(calls, now=None, who=None):
    """Append one rate-log line at most every 5 min and drop lines older than 14 days.
    calls = [(ts, who, caller, endpoint)] (ghcache._calls()). Returns the line written or None."""
    now = time.time() if now is None else now
    try: last = float(LOG.read_text(encoding="utf-8").splitlines()[-1].split()[0])
    except (OSError, IndexError, ValueError): last = 0
    if now - last < LOG_EVERY: return None
    per = {}
    for t, _w, caller, _e in calls:
        if now - LOG_EVERY <= t <= now + 1: per[caller] = per.get(caller, 0) + 1
    d = _load()
    p = pct(who)
    line = (f"{now:.0f} {level(who)} {'?' if p is None else p}% " + ",".join(f"{k}={v[0]}/{v[1]}" for k, v in sorted(d.items()))
            + " readers: " + (" ".join(f"{k}={n}" for k, n in sorted(per.items())) or "none"))
    try:
        RUNS.mkdir(parents=True, exist_ok=True)
        keep = [l for l in LOG.read_text(encoding="utf-8").splitlines() if _fresh(l, now)] if LOG.exists() else []
        LOG.write_text("\n".join(keep + [line]) + "\n", encoding="utf-8")
    except OSError: return None
    return line

def _fresh(l, now):
    try: return now - float(l.split()[0]) <= KEEP_S
    except (IndexError, ValueError): return False
