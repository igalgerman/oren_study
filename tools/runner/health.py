"""#1222 System health, build 1 (H1-H4 of docs/design/1068-system-health.md): the core and the collectors. No Claude tokens, no LLM, no play data (#786).
Every tick (5 min, one watchdog step `health_tick`) it only READS what already exists and appends one row {ts, id, v, c} per metric to
.runs/health/metrics.jsonl (c = g / y / r, n = grey "no data": too little data never makes red). Raw rows are kept 7 days; an hourly
rollup (p50, p95, min, max, n) is kept 120 days and is what baselines read later. state.json = colour and since per metric (+ the small trackers
that need a memory), health.beat = written at the END of a successful tick.
This file only measures. The red alarm, healing ladder, card and daily line are health_act.py (#1223, H5-H8), called by the watchdog after each tick.
Thresholds: config.toml [health] `F1 = [yellow_at, red_at]` overrides the numbers below (section 2 of the design).
GitHub: at most one `actions/runs` read per 10 min, behind budget.allow("health") (no call when the budget is low). Deploy results and the
voice-missing line come from gh_cache.json `deploys` (#815, the watchdog's one batched read): no extra call.
Usage: python3 tools/runner/health.py --text      (prints the latest value and colour of every metric)"""
import calendar, json, os, re, statistics, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import no_lane as NL
import runner_stack       # #5191: stack_holders only (runner itself is not imported)
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
import stats, causes, localcfg, pc_down as PD   # localcfg: #1837

STEP_S = 300                    # one tick per 5 min
RAW_KEEP_S, ROLL_KEEP_S = 7 * 86400, 120 * 86400
MIN_N = 5                       # a median over fewer than 5 samples is "no data" (grey), never red
HOUR, DAY = 3600, 86400
RUNS_EVERY_S, PROBE_EVERY_S = 600, 300
CONTROL_URL = "https://api.github.com/"   # #4766: another provider than the site (Cloudflare); any answer = this PC is online
RUNS_MAX_PAGES, RUNS_WINDOW_S = 10, 25 * 3600   # #2027: pages of 100 runs, newest first, until one is older than the 24 h window + 1 h
TEST_WORKFLOW, DEPLOY_WORKFLOW = "tests", "deploy"  # .github/workflows/tests.yml / deploy.yml (by their `name:`)
OWNER_ONLY = {"owner-merge", "no-automerge"}
HELD_LABELS = {NL.OWNER_STEP, "later", "parked-final"} | OWNER_ONLY   # #5078: put aside on purpose, nobody can act on it
GROUPS = ["FLOW", "THROUGHPUT", "QUALITY", "CAPACITY", "STUCK", "INFRA", "OWNER", "GAME"]

def hdir(runs=None):
    d = Path(runs or RUNS) / "health"; d.mkdir(parents=True, exist_ok=True); return d

# ---------- H1: registry and colours ----------
SPECS = {}                      # id -> {group, label, dir, th, incl, unit, cap, fn}

def metric(id, group, label, dir="low", th=None, incl=False, unit="min", cap=None):
    """Register a collector. dir 'low' = lower is better: green below th[0], yellow below th[1], else red (incl: <= instead of <).
    dir 'high' = higher is better: green at or above th[0], yellow at or above th[1], else red. th None = shown only (always green).
    cap 'y' = never worse than yellow (info only). A collector returns None (no data), a number, or (number, colour) for a rule that needs its own colour."""
    def deco(fn):
        SPECS[id] = {"group": group, "label": label, "dir": dir, "th": th, "incl": incl, "unit": unit, "cap": cap, "fn": fn}
        return fn
    return deco

def colour(spec, v, th=None):
    if v is None: return "n"
    th = th or spec["th"]
    if not th: return "g"
    a, b = th
    if spec["dir"] == "low":
        lt = (lambda x, t: x <= t) if spec["incl"] else (lambda x, t: x < t)
        c = "g" if lt(v, a) else "y" if lt(v, b) else "r"
    else:
        c = "g" if v >= a else "y" if v >= b else "r"
    return "y" if c == "r" and spec["cap"] == "y" else c

def norm(spec, res, cfg=None):
    """A collector result -> (value or None, colour). cfg = the [health] table (per-metric [yellow, red] overrides)."""
    c = None
    if isinstance(res, tuple): res, c = res
    if res is None: return None, "n"
    res = round(float(res), 4)
    if c is None:
        th = None
        for k, v in (cfg or {}).items():
            if SPECS.get(k) is spec: th = v
        c = colour(spec, res, th)
    return res, c

def overall(colours):
    cs = set(colours)
    return "r" if "r" in cs else "y" if "y" in cs else "g" if "g" in cs else "n"

def load_cfg(conf=None):
    """config.toml [health]: {id: [yellow, red]}."""
    if conf is None:
        try: conf = localcfg.load(HERE)   # #1837
        except Exception: conf = {}
    return {k: list(v) for k, v in (conf.get("health") or {}).items() if isinstance(v, list) and len(v) == 2}

# ---------- H1: store ----------
def read_rows(path):
    out = []
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            try: out.append(json.loads(line))
            except ValueError: pass
    except OSError: pass
    return out

def _write_rows(path, rows):
    Path(path).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")

def append_rows(d, rows, name="metrics.jsonl"):
    with open(Path(d) / name, "a", encoding="utf-8", newline="\n") as f:
        for r in rows: f.write(json.dumps(r, ensure_ascii=False) + "\n")

def _pct(xs, p):
    xs = sorted(xs); k = (len(xs) - 1) * p; lo = int(k); hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)

def rollup(d, now):
    """Hourly rows {hour, id, p50, p95, min, max, n} for every COMPLETE hour of the raw rows that is not in the rollup yet."""
    d = Path(d)
    have = {(r["hour"], r["id"]) for r in read_rows(d / "rollup.jsonl")}
    cur = {}
    for r in read_rows(d / "metrics.jsonl"):
        if not isinstance(r.get("v"), (int, float)) or r.get("c") == "n": continue
        h = int(r["ts"]) - int(r["ts"]) % HOUR
        if h + HOUR > now or (h, r["id"]) in have: continue
        cur.setdefault((h, r["id"]), []).append(float(r["v"]))
    new = [{"hour": h, "id": i, "p50": round(_pct(v, .5), 4), "p95": round(_pct(v, .95), 4), "min": min(v), "max": max(v), "n": len(v)} for (h, i), v in sorted(cur.items())]
    if new: append_rows(d, new, "rollup.jsonl")
    return new

def prune(d, now):
    d = Path(d)
    raw = read_rows(d / "metrics.jsonl")
    if raw and any(r.get("ts", 0) < now - RAW_KEEP_S for r in raw): _write_rows(d / "metrics.jsonl", [r for r in raw if r.get("ts", 0) >= now - RAW_KEEP_S])
    roll = read_rows(d / "rollup.jsonl")
    if roll and any(r.get("hour", 0) < now - ROLL_KEEP_S for r in roll): _write_rows(d / "rollup.jsonl", [r for r in roll if r.get("hour", 0) >= now - ROLL_KEEP_S])

def baseline(d, id, now, days=7):
    """Median of the hourly p50 of one metric over the last `days` days; None = no history."""
    xs = [r["p50"] for r in read_rows(Path(d) / "rollup.jsonl") if r.get("id") == id and r.get("hour", 0) >= now - days * DAY]
    return statistics.median(xs) if len(xs) >= 3 else None

# ---------- pure helpers on the existing data ----------
def iso(s):
    try: return calendar.timegm(time.strptime((s or "")[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError: return 0

def labels(i): return {l.get("name") if isinstance(l, dict) else l for l in i.get("labels") or []}
def _med(xs): return statistics.median(xs) if len(xs) >= MIN_N else None

def run_table(events, now, hours=24, *, per_attempt=False, closes=None):
    """Keep the current cycle per issue, or the latest attempt for worker time.
    #6573: closes = {issue: [close times]} (note_closes): a start after a close that came with no merge begins a new cycle (`closed` = that close).
    #6573: a worker_done with via "none" (an auto-resume: no model ran) or from Codex (no runner start) marks the PR of a cycle, but `timed` is False:
    it is no worker time. Per attempt, a resume is no attempt: the one before it stays."""
    per = {}
    for e in sorted(events, key=lambda e: e.get("ts", 0)):
        n, ev, ts = e.get("issue"), e.get("event"), e.get("ts", 0)
        p = per.get(n)
        if ev == "start":
            cut = max((t for t in (closes or {}).get(n, ()) if p["start"] < t <= ts), default=None) if p and "merged" not in p else None
            if per_attempt or p is None or "merged" in p or cut:
                per[n] = {"issue": n, "start": ts, "model": e.get("model"), **({"closed": cut} if cut else {})}
                if per_attempt and p: per[n]["prev"] = {k: v for k, v in p.items() if k != "prev"} if "wd" in p else p.get("prev")
        elif p is not None and (per_attempt or "merged" not in p):
            if ev == "worker_done" and "wd" not in p:
                if per_attempt and e.get("via") == "none":
                    p = per.pop(n).get("prev")
                    if p: per[n] = p
                    continue
                p["wd"], p["timed"] = ts, e.get("via") != "none" and e.get("lane") != "codex"
                p["model"] = e.get("model") or p.get("model")
            elif ev == "merged" and "merged" not in p:
                p["merged"] = ts
        # #6372: the time a PR waits for the owner (F3 and F4 leave it out): from the first such wait to the next start or merge
        if p is None: continue
        if ev in ("start", "merged") and "held_at" in p:
            p["held"] = p.get("held", 0) + ts - p.pop("held_at")
        elif ev == "waiting" and "wd" in p and "merged" not in p and (e.get("why") == "owner gate" or e.get("owner")):
            p.setdefault("held_at", ts)
    lo = now - hours * HOUR
    return [p for p in per.values() if lo < p.get("wd", 0) <= now or lo < p.get("merged", 0) <= now]

def state_counts(cache, ready=()):
    """Issues per state right now (the F5 series: multiply by the tick length for minutes per state)."""
    out = {"ready": len(ready), "running": 0, "blocked": 0, "waiting-owner": 0, "review": 0}
    for i in (cache or {}).get("open") or []:
        l = labels(i)
        if {"ready-for-human", "waiting-owner"} & set(l): out["waiting-owner"] += 1
        elif "blocked" in l: out["blocked"] += 1
        elif NL.held(l): pass      # #6594: verifying / stuck are neither blocked nor running
        elif "in-progress" in l and not NL.no_lane(l): out["running"] += 1
    out["review"] = sum(1 for p in (cache or {}).get("prs") or [] if _open_pr(p) and not p.get("isDraft"))
    return out

def _open_pr(p): return (p.get("state") in (None, "OPEN")) and not p.get("mergedAt") and not p.get("closedAt")

# ---------- H2: FLOW + THROUGHPUT ----------
@metric("F1", "FLOW", "ready wait: oldest startable issue (min)", th=(60, 180))
def f1(c):
    # #1832: ready_free = first seen next in line for a free lane; brake, full lanes and queue turn are not a wait
    seen, ages = c["ready_free"] if "ready_free" in c else (c.get("ready_seen") or {}), []
    for n in c.get("ready") or []:
        if n in seen: ages.append((c["now"] - seen[n]) / 60)
    return max(ages) if ages else 0.0

@metric("F2", "FLOW", "start to PR, median 24 h (min)", th=(45, 90))
def f2(c):
    return _med([(p["wd"] - p["start"]) / 60 for p in run_table(c.get("events") or [], c["now"], closes=c.get("closes")) if p.get("timed") and c["now"] - DAY < p["wd"] <= c["now"]])

@metric("F3", "FLOW", "PR to merge, median 24 h (min)", th=(40, 90))
def f3(c):
    return _med([(p["merged"] - p["wd"] - p.get("held", 0)) / 60 for p in run_table(c.get("events") or [], c["now"], closes=c.get("closes")) if "merged" in p and "wd" in p and c["now"] - DAY < p["merged"] <= c["now"]])

@metric("F4", "FLOW", "issue to merge, median 24 h (min)", th=(180, 360))
def f4(c):
    seen, xs = c["ready_free_seen"] if "ready_free_seen" in c else (c.get("ready_seen") or {}), []   # #3161: same free-lane rule as F1 (brake / full-lane time is not a wait)
    for p in run_table(c.get("events") or [], c["now"], closes=c.get("closes")):
        if "merged" in p and c["now"] - DAY < p["merged"] <= c["now"]:
            wait = max(0, p["start"] - seen[p["issue"]]) if seen.get(p["issue"], -1) >= p.get("closed", 0) else 0      # #6573: ready before the close = the cycle before
            xs.append((wait + p["merged"] - p["start"] - p.get("held", 0)) / 60)      # the owner wait F3 leaves out (#6372)
    return _med(xs)

def _chain(i, open_nums):
    """True when the issue body has a `Blocked by: #n` line naming a still-open issue."""
    for m in re.finditer(r"Blocked by:?([^\n]*)", i.get("body") or "", re.I):
        if any(int(n) in open_nums for n in re.findall(r"#(\d+)", m[1])): return True
    return False

def _held(i, now):
    """#5078: True when the issue is held on purpose: a hold label, or a Due line still in the future."""
    if labels(i) & HELD_LABELS: return True
    import due                     # lazy: due imports the runner
    d = due.due_of(i.get("body"))
    return bool(d) and d[1] > now

def _blocked_age(c):
    if "open" not in (c.get("cache") or {}): return None          # no issue list = no data (grey), not "nothing blocked"
    seen, ages = c["blocked_free"] if "blocked_free" in c else (c.get("blocked_seen") or {}), []   # #1832: same free-lane rule as F1
    opn = {i["number"] for i in c["cache"]["open"] or []}
    for i in c["cache"]["open"] or []:
        l = labels(i)
        if _chain(i, opn): continue    # #1833: waits behind an open blocker = a chain, not stuck
        if _held(i, c["now"]): continue
        if "blocked" in l and "ready-for-human" not in l: ages.append((c["now"] - seen.get(i["number"], c["now"])) / 60)
    return max(ages) if ages else 0.0

@metric("F5", "FLOW", "oldest blocked issue, not waiting for the owner (min)", th=(360, 1440))
def f5(c): return _blocked_age(c)

@metric("F6", "FLOW", "review fix rate, 24 h", th=(0.25, 0.40), incl=True, unit="")
def f6(c):
    ev = [e for e in c.get("events") or [] if c["now"] - DAY < e.get("ts", 0) <= c["now"]]
    p, fixes = causes.review_counts(ev)      # #2026: reviewer verdicts only (no pre-check bounce, no tester FAIL)
    f = len(fixes)
    return f / (p + f) if p + f >= MIN_N else None

@metric("F7", "FLOW", "CI duration of the tests workflow on PRs, median 24 h (min)", th=(10, 18))
def f7(c):
    """From the Actions runs this job already reads (the cached PR rollup has no names or times): run_started_at to updated_at."""
    xs = []
    for r in _done(c, event="pull_request"):
        a, b = iso(r.get("run_started_at")), iso(r.get("updated_at"))
        if a and b > a and c["now"] - DAY < b <= c["now"]: xs.append((b - a) / 60)
    return _med(xs)

@metric("F8", "FLOW", "worker time, slowest model median 24 h (min)", th=(45, 90))
def f8(c):
    by = {}
    now = c["now"]
    runner_events = []
    for e in c.get("events") or []:
        if e.get("lane") == "codex" and e.get("event") == "worker_done":
            # This producer has no runner start. Legacy completions have no measured time.
            elapsed = e.get("worker_elapsed_s")
            if elapsed is not None and now - DAY < e["ts"] <= now:
                by.setdefault(e.get("model") or "unknown", []).append(elapsed / 60)
        else:
            runner_events.append(e)
    for p in run_table(runner_events, now, per_attempt=True):
        if "wd" in p and now - DAY < p["wd"] <= now:
            by.setdefault(p.get("model") or "sonnet", []).append((p["wd"] - p["start"]) / 60)
    meds = [m for m in (_med(v) for v in by.values()) if m is not None]
    return max(meds) if meds else None

@metric("T1", "THROUGHPUT", "merges per hour, last 6 h", dir="high", th=(2, 1), unit="/h")
def t1(c):
    n = stats.merged_count(c.get("events") or [], c["now"] - 6 * HOUR, c["now"])      # #5275: PRs, not issues (as C6, #3557)
    v = n / 6
    return v if len(c.get("ready") or []) >= 3 else (v, "g")          # judged only while work waits

@metric("T2", "THROUGHPUT", "closed minus created issues, 3 days", dir="high", th=(-3, -9), cap="y", unit="")
def t2(c):
    ca = c.get("cache") or {}
    if "open" not in ca: return None
    lo, closed, created = c["now"] - 3 * DAY, 0, 0
    for i in (ca.get("open") or []) + (ca.get("closed") or []):
        if iso(i.get("createdAt")) > lo: created += 1
        if iso(i.get("closedAt")) > lo: closed += 1
    return closed - created

@metric("T3", "THROUGHPUT", "open P0-P2 trend, issues per day over 7 days", th=(0, 5), incl=True, unit="/d")
def t3(c):
    ca = c.get("cache") or {}
    if "open" not in ca: return None
    cl, covered_from = ca.get("closed_history"), ca.get("closed_covered_from")
    if cl is None or covered_from is None or covered_from > c["now"] - 7 * DAY: return None
    items = [(iso(i.get("createdAt")), iso(i.get("closedAt")) or 1 << 60) for i in (ca.get("open") or []) + cl if labels(i) & {"P0", "P1", "P2"}]
    pts = [(k, sum(1 for a, b in items if a <= c["now"] - (7 - k) * DAY < b)) for k in range(8)]
    # #1730: MEDIAN daily change, so a few burst days of filings (a batch, an audit; 10 and 12 Dec both burst) are not a trend; a steady rise still is
    d = [pts[k + 1][1] - pts[k][1] for k in range(7)]
    return round(statistics.median(d), 2) + 0.0

# ---------- H3: QUALITY + OWNER + GAME ----------
def _done(c, **kw):
    """Completed runs of the tests workflow in the last 24 h (kw: event / branch)."""
    out = []
    for r in c.get("runs") or []:
        if r.get("name") != TEST_WORKFLOW or r.get("status") != "completed" or r.get("conclusion") not in ("success", "failure"): continue
        if kw.get("event") and r.get("event") != kw["event"]: continue
        if kw.get("branch") and r.get("head_branch") != kw["branch"]: continue
        out.append(r)
    return out

@metric("Q1", "QUALITY", "review PASS share, 24 h (shown only)", unit="")
def q1(c):
    v = f6(c)
    return None if v is None else 1 - v

@metric("Q2", "QUALITY", "CI fail rate on PRs, 24 h", th=(0.15, 0.30), incl=True, unit="")
def q2(c):
    rs = [r for r in _done(c, event="pull_request") if c["now"] - DAY < iso(r.get("updated_at")) <= c["now"]]
    return sum(r["conclusion"] == "failure" for r in rs) / len(rs) if len(rs) >= MIN_N else None

@metric("Q3", "QUALITY", "main red minutes (newest main run)", th=(0, 15), incl=True)
def q3(c):
    rs = sorted(_done(c, event="push", branch="main"), key=lambda r: iso(r.get("updated_at")))
    if not rs: return None
    r = rs[-1]
    return (c["now"] - iso(r["updated_at"])) / 60 if r["conclusion"] == "failure" else 0.0

@metric("Q4", "QUALITY", "reverts on main, 7 days", th=(1, 2), unit="")
def q4(c):
    if c.get("main_commits") is None: return None
    return float(sum(1 for m in c["main_commits"] if c["now"] - 7 * DAY < m.get("ts", 0) <= c["now"] and (m.get("subject") or "").startswith("Revert")))

def _reopen_time(entry):
    """Old state stored bare timestamps."""
    return entry["ts"] if isinstance(entry, dict) else entry


@metric("Q5", "QUALITY", "reopened issues, 7 days", th=(1, 3), incl=True, unit="")
def q5(c):
    if c.get("reopened") is None: return None
    return float(sum(1 for t in map(_reopen_time, c["reopened"]) if c["now"] - 7 * DAY < t <= c["now"]))

@metric("Q6", "QUALITY", "flaky: commits whose tests passed only on a re-run, 7 days", th=(0, 2), incl=True, unit="")
def q6(c):
    if c.get("flaky") is None: return None
    return float(sum(1 for t in c["flaky"].values() if c["now"] - 7 * DAY < t <= c["now"]))

def _canary_limit_h():
    """#3665/#4576: how long without an OK canary run is still on schedule = the canary's own cadence (config canary_minutes) + its give-up time (canary.py)."""
    try:
        import canary as CA
        return CA.cadence_h() + CA.GIVE_UP_H      # #4576: canary.py's own cadence (hygiene flag, EVERY_H, config canary_minutes): one definition
    except Exception: return 6 + 3      # canary.py cannot load: the old 6 h interval + 3 h give-up

@metric("Q7", "QUALITY", "canary: failures among the last 3 runs", unit="")
def q7(c):
    h = sorted(c.get("canary_hist") or [])
    if not h: return None
    last3 = h[-3:]; fails = sum(1 for _, ok in last3 if not ok)
    last_ok = max((t for t, ok in h if ok), default=0)
    if not last3[-1][1] or c["now"] - last_ok > _canary_limit_h() * HOUR: return fails, "r"
    return fails, "y" if fails else "g"

@metric("Q8", "QUALITY", "deploy: 0 ok, 1 ok after a failed one, 2 failed", unit="")
def q8(c):
    """The `deploy` commit statuses of the last main commits (gh_cache `deploys`, #815; posted by every real deploy, also with deploy_in_ci)."""
    d = c.get("deploy_states")
    if not d: return None
    if d[0] != "SUCCESS": return 2, "r"
    return (1, "y") if len(d) > 1 and d[1] != "SUCCESS" else (0, "g")

@metric("O1", "OWNER", "open owner questions: oldest (h)", th=(12, 36), unit="h")
def o1(c):
    ages = c.get("owner_open")
    if ages is None: return None
    v = max(ages) / HOUR if ages else 0.0
    col = colour(SPECS["O1"], v, (c.get("cfg") or {}).get("O1"))
    return v, ("y" if col == "g" and len(ages) > 3 else col)

@metric("O2", "OWNER", "owner answer time, median 7 days (h)", th=(2, 8), unit="h")
def o2(c):
    xs = c.get("owner_answers")
    return None if xs is None or len(xs) < MIN_N else statistics.median(xs) / HOUR

@metric("G1", "GAME", "live site: probes ok among the last 3", unit="")
def g1(c):
    p = (c.get("probes") or [])[-3:]
    if len(p) < 3: return None
    ok = sum(1 for x in p if x.get("ok"))
    return ok, "g" if ok == 3 else "y" if ok == 2 else "r"

@metric("G2", "GAME", "deploy age: oldest game commit not deployed (min)", th=(30, 60))
def g2(c):
    """game_pending = commit times of the game commits on main after the last really deployed sha (see deployed_sha); None = unknown."""
    pend = c.get("game_pending")
    if pend is None: return None
    return (c["now"] - min(pend)) / 60 if pend else 0.0

def deploy_states(deploys, repo=None):
    """gh_cache `deploys` -> the `deploy` status states (upper case) of the last main commits, newest first (repo None = every repo)."""
    out = []
    for r, cs in (deploys or {}).items():
        if repo and r != repo: continue
        out += [str(((x.get("ctx") or {}).get("deploy") or {}).get("state", "")).upper() for x in cs or [] if (x.get("ctx") or {}).get("deploy")]
        if repo or out: break
    return out

def deployed_sha(deploys, runs, repo=None):
    """The newest main sha that really went live: the newest commit whose `deploy` status is SUCCESS (#815, #1541); else the head_sha
    of the newest successful deploy-workflow run on main. None = unknown."""
    for r, cs in (deploys or {}).items():
        if repo and r != repo: continue
        for x in cs or []:
            if str(((x.get("ctx") or {}).get("deploy") or {}).get("state", "")).upper() == "SUCCESS": return x.get("oid")
    rs = [r for r in runs or [] if r.get("name") == DEPLOY_WORKFLOW and r.get("head_branch") == "main" and r.get("conclusion") == "success"]
    return max(rs, key=lambda r: iso(r.get("updated_at"))).get("head_sha") if rs else None

def voice_line(deploys):
    """The voice-missing description of the newest main commit that has one (the deploy workflow posts it on the deployed sha)."""
    for cs in (deploys or {}).values():
        for x in cs or []:
            v = (x.get("ctx") or {}).get("voice-missing")
            if v: return v.get("description")
    return None

def parse_voice_missing(text):
    """The voice-missing status line of the deploy workflow ('N of M kid sentences have no recording yet ...') -> % with audio, None = unreadable."""
    m = re.search(r"(\d+) of (\d+)", text or "")
    return round(100 * (1 - int(m[1]) / int(m[2])), 2) if m and int(m[2]) else None

@metric("G3", "GAME", "audio coverage of the kid sentences (%)", dir="high", th=(100, 98), unit="%")
def g3(c): return c.get("audio_pct")

# ---------- H4: CAPACITY + STUCK + INFRA (read the existing states; no IDLE / #710 / #1057 rule is recomputed, nothing alarms) ----------
def _sustained(c, key, bad):
    """True when `bad` has held for the whole window the caller applies (minutes since first seen bad); the first-seen time lives in ctx['sust'] (persisted)."""
    s = c.setdefault("sust", {})
    if not bad: s.pop(key, None); return 0.0
    return (c["now"] - s.setdefault(key, c["now"])) / 60

@metric("C1", "CAPACITY", "lanes busy / allowed (colour = the #1067 IDLE decision)", dir="high", unit="")
def c1(c):
    """The colour is READ from .runs/usage_alarms.json (#710/#1067, no second computation): IDLE active = red, its idle clock running
    (state.idle_since) = yellow, else green; no file = grey. busy / allowed is the shown value; at >= 1 (no free lane now, so no IDLE) the stored decision is
    out of date (written by an earlier tick) and the colour is green. #3574: so too when no ready task can start now (`lanes_held` names the holders)."""
    allowed, busy, ua = c.get("lanes_allowed"), c.get("lanes_busy"), c.get("usage_alarms")
    v = busy / allowed if allowed and busy is not None else None
    if ua is None: return None if v is None else (v, "n")
    if v is not None and (v >= 1 or c.get("lanes_held")): return v, "g"
    col = "r" if "IDLE" in (ua.get("active") or []) else "y" if (ua.get("state") or {}).get("idle_since") else "g"
    return (0.0 if v is None else v), col

@metric("C2", "CAPACITY", "idle minutes in 24 h (lanes free, work ready)", th=(60, 180), incl=True)
def c2(c):
    if c.get("idle_ticks") is None: return None
    return float(sum(1 for t in c["idle_ticks"] if c["now"] - DAY < t <= c["now"]) * STEP_S / 60)

# #3120 verdict (17 and 22 Dec alerts): expected, the limits stay. A yellow C3 is a long pass, mostly serial start checks on a slow GitHub; since #2294 each such step stops
# after runner_spent.START_CHECK_S. A normal pass is under 3 min. A new yellow sample of this kind needs no new investigation.
@metric("C3", "CAPACITY", "pass.lock held (min)", th=(3, 10), incl=True)        # FileLock('pass'), the lock pass_lock_tick reads
def c3(c): return float(c.get("lock_min") or 0)

@metric("C4", "CAPACITY", "GitHub budget: minutes in critical, 24 h", unit="min")
def c4(c):
    lv = c.get("budget_level")
    if lv is None: return None
    mins = float(sum(1 for t in c.get("crit_ticks") or [] if c["now"] - DAY < t <= c["now"]) * STEP_S / 60)
    col = "r" if lv == "critical" and mins > 10 else "y" if lv in ("slow", "critical") or mins > 0 else "g"
    return mins, col

@metric("C5", "CAPACITY", "usage alarms active (#710; IDLE is C1's)", unit="")
def c5(c):
    ua = c.get("usage_alarms")
    if ua is None: return None
    act = set(ua.get("active") or [])
    stale = _sustained(c, "C5:STALE", "STALE" in act)
    if act & {"OVERUSE"} or ("STALE" in act and stale >= 60): col = "r"
    elif act & {"UNDERUSE", "BEHIND", "PLAN CHANGED", "STALE"}: col = "y"
    else: col = "g"
    return float(len(act - {"IDLE", "STOPPED"})), col

@metric("C6", "CAPACITY", "usage per merged PR (week-% per merge, 24 h)", unit="pts")
def c6(c):
    merges = stats.merged_count(c.get("events") or [], c["now"] - DAY, c["now"])      # #3557: PRs, not issues: a task with many PRs counted as one merge
    hist = sorted((h for h in c.get("hist") or [] if c["now"] - DAY <= h.get("at", 0) <= c["now"] and h.get("week") is not None), key=lambda h: h["at"])
    if merges < MIN_N or len(hist) < 2: return None
    moved = sum(max(0.0, b["week"] - a["week"]) for a, b in zip(hist, hist[1:]))
    v = moved / merges
    base = (c.get("baseline") or {}).get("C6")
    if not base: return v, "g"
    return v, "r" if v > 1.5 * base else "y" if v > 1.25 * base else "g"

def ready_split(cache, R=None):
    """#2724: ready_hold.split of the gh cache (startable / owner-held / core-held ready issues); None when it cannot be computed (then every ready tick counts, as before)."""
    try:
        import ready_hold
        R = R or __import__("runner")
        open_ = [{**i, "labels": [l["name"] if isinstance(l, dict) else l for l in i.get("labels") or []]} for i in (cache or {}).get("open") or []]
        issues, _ = R.gate(open_)
        return ready_hold.split(issues, (cache or {}).get("prs"), R.core_limit_now(), R.core_held(), runner=R, game_prs=ready_hold.game_prs(cache))
    except Exception: return None

def queue_head(nums, issues, n, R):
    """#1832: the first `n` of the ready numbers `nums` in the order the pass takes them (runner.order_key over the open `issues`); by number when that order cannot be read."""
    by = {i["number"]: i for i in issues}
    try: key = R.order_key(issues); return sorted(nums, key=lambda k: key(by[k]))[:n]
    except Exception: return sorted(nums)[:n]

def idle_split(c):
    """#2724: the last 24 h of the C2 minutes by cause, counts only: {startable, owner, core} minutes (startable = counted by C2), and the main cause by name."""
    cnt = lambda ts: float(sum(1 for t in ts if c["now"] - DAY < t <= c["now"]) * STEP_S / 60)
    held = c.get("idle_held") or []
    out = {"startable": cnt(c.get("idle_ticks") or []), "owner": cnt([t for t, k in held if k == "owner"]), "core": cnt([t for t, k in held if k == "core"]), "day": cnt([t for t, k in held if k == "day"])}      # #4429: day = minutes the daily budget stopped a start (not startable idle time)
    import ready_hold
    return {**out, "main": ready_hold.main_cause(out)}

def _issue_signs(i, prs):
    """Newest sign of life (epoch) of an in-progress issue: a comment on it or a commit on its lane branch."""
    t = [iso(x.get("createdAt")) for x in i.get("comments") or []]
    for p in prs:
        if p.get("headRefName") in (f"lane/{i['number']}",): t += [iso(x.get("committedDate")) for x in p.get("commits") or []]
    return max(t) if t else 0

@metric("S1", "STUCK", "silent cloud run: minutes since the last comment or commit (worst)", th=(20, 45))
def s1(c):
    ca, worst = c.get("cache"), 0.0
    if not ca or "open" not in ca: return None          # no list = no data (grey)
    for i in ca.get("open") or []:
        l = labels(i)
        if "in-progress" not in l or NL.no_lane(l) or _waits_on_stack(ca, i.get("number")): continue
        t = _issue_signs(i, ca.get("prs") or [])
        if t: worst = max(worst, PD.up_age(t, c["now"], PD.load()) / 60)   # #3564
    return worst

def _owner_waiting(ca, p):
    """#4407: the PR waits for the owner: its own Tier R label, the label on its linked issue (lane/<n> head or Fixes line; one read of the cache lists), or a Tier R path (the merge-gap rule)."""
    if labels(p) & OWNER_ONLY: return True
    try:
        import mergegap
        n = mergegap.conflicts.issue_of(p)
        il = next((labels(i) for i in (ca.get("open") or []) + (ca.get("closed") or []) if n and i.get("number") == n), set())
        return bool(il & OWNER_ONLY) or bool(mergegap._path_owner(p)) or _stacked_owner(ca, n)
    except Exception: return False

def _stacked_owner(ca, n):
    """#5028: issue n is STACKED (#3047, RUNS/<n>/stacked_on) on a blocker whose PR waits for the owner's merge-OK; while that blocker is open
    (the cache's open list) the PR cannot merge (runner.stack_refusal), so it waits for the owner too.
    #5191: also through an issue the PR names (a stack on a stack), see runner_stack.stack_holders."""
    if not n: return False
    return bool(runner_stack.stack_holders(n, ca.get("prs"), {i.get("number") for i in ca.get("open") or []}, RUNS))

def _waits_on_stack(ca, n):
    """#5191: issue n's only step left is the merge of its open PR, and the stack holds that merge: no run to be silent. A draft, a conflict or a red check is still work."""
    import conflicts
    mine = [p for p in ca.get("prs") or [] if _open_pr(p) and conflicts.issue_of(p) == n]
    busy = any(p.get("isDraft") or conflicts.is_dirty(p) or any((c.get("conclusion") or "") in ("FAILURE", "ERROR") for c in p.get("statusCheckRollup") or []) for p in mine)
    return bool(mine) and not busy and _stacked_owner(ca, n)

@metric("S2", "STUCK", "oldest open PR not held for the owner (min)", th=(240, 720))
def s2(c):
    ca = c.get("cache")
    if not ca or "prs" not in ca: return None          # no list = no data (grey)
    ages = [a for a, _ in s2_ages(ca, c["now"])]
    return max(ages) if ages else 0.0

def s2_ages(ca, now):
    """[(minutes, PR)] of the PRs S2 counts: open, no draft, not held for the owner (#6750 names the task of the oldest)."""
    return [(PD.up_age(iso(p.get("createdAt")), now, PD.load()) / 60, p) for p in ca.get("prs") or [] if _open_pr(p) and not p.get("isDraft") and not _owner_waiting(ca, p) and iso(p.get("createdAt"))]

@metric("S3", "STUCK", "conflicting PR: minutes since first seen (worst)", th=(0.001, 30))
def s3(c):
    ca = c.get("cache")
    if not ca or "prs" not in ca: return None          # no list = no data (grey)
    seen, ages = c.get("dirty_seen") or {}, []
    for p in ca.get("prs") or []:
        if _open_pr(p) and not _owner_waiting(ca, p) and (p.get("mergeable") == "CONFLICTING" or p.get("mergeStateStatus") == "DIRTY"):
            ages.append((c["now"] - seen.get(p["number"], c["now"])) / 60)
    if not ages: return 0.0
    v = max(ages)
    return v, colour(SPECS["S3"], v, (c.get("cfg") or {}).get("S3")) if v >= 30 else "y"     # a conflict seen now is yellow, not green

@metric("S4", "STUCK", "oldest blocked issue without ready-for-human (min)", th=(360, 1440))
def s4(c): return _blocked_age(c)

@metric("I1", "INFRA", "watchdog beat age (min)", th=(2, 5))
def i1(c):
    a = (c.get("beat_age") or {}).get("watchdog")
    return None if a is None else a / 60

@metric("I2", "INFRA", "runner pass age while work is ready (min)", th=(15, 30))
def i2(c):
    a = c.get("pass_age_min")
    if a is None: return None
    return a if (c.get("ready") and not c.get("rate_limited") and not c.get("gov_zero")) else (a, "g")     # #3534: a governor 0 held on purpose (budget 0, pace brake, night 0) starts no pass: no wait

@metric("I3", "INFRA", "control sessions alive (context share checked)", unit="")
def i3(c):
    alive, want = c.get("control_alive"), c.get("control_expected")
    if alive is None or not want: return None
    lim, toks = c.get("ctx_limit") or 0, c.get("ctx_tokens") or {}
    share = max((t / lim for t in toks.values()), default=0.0) if lim else 0.0
    col = "r" if alive < want or share >= 1.0 else "y" if share >= 0.8 else "g"
    return float(alive), col

I4_RED_MIN = 60     # #4678: high PC load (RAM >= 90% or CPU >= 95%) is red only after it held this many minutes (a short spike stays yellow)

@metric("I4", "INFRA", "PC load: max of RAM used % and CPU %", unit="%")
def i4(c):
    pc = c.get("pc")
    if not pc or pc.get("ram_free") is None and pc.get("cpu") is None: return None
    ram, cpu = 100 - float(pc.get("ram_free") if pc.get("ram_free") is not None else 100), float(pc.get("cpu") or 0)
    red = ram >= 90 or cpu >= 95
    held = _sustained(c, "I4", red)
    col = "r" if red and held >= I4_RED_MIN else "y" if red or ram >= 75 or cpu >= 80 else "g"
    return max(ram, cpu), col

@metric("I5", "INFRA", "health job beat age (min)", th=(10, 15))
def i5(c):
    a = (c.get("beat_age") or {}).get("health")
    return None if a is None else a / 60

# ---------- H1: collect, backfill ----------
def collect(ctx):
    """Run every collector on one ctx. One failing collector never stops the others. -> (rows, {id: error})."""
    now, cfg, rows, errs = ctx["now"], ctx.get("cfg") or {}, [], {}
    ctx.setdefault("cfg", cfg)
    for id, spec in SPECS.items():
        if ctx.get("cache_stale") and id in CACHE_IDS:      # #3658: stale copy = no value (grey), the collector is not even asked
            rows.append({"ts": int(now), "id": id, "v": None, "c": "n"}); continue
        try: v, c = norm(spec, spec["fn"](ctx), cfg)
        except Exception as e: errs[id] = repr(e); continue
        row = {"ts": int(now), "id": id, "v": v, "c": c}
        if id == "F5" and not ctx.get("cache_stale"): row["x"] = state_counts(ctx.get("cache"), ctx.get("ready") or [])
        rows.append(row)
    return rows, errs

# #3658: metrics read from the GitHub cache copy (or from trackers fed by it). While the copy is older than CACHE_STALE_S they are grey, never a number from the old copy or a 0 for "unknown".
CACHE_IDS = ("F1", "F4", "F5", "T1", "T2", "T3", "C1", "C2", "Q5", "Q8", "O1", "O2", "G2", "G3", "S1", "S2", "S3", "S4")
CACHE_STALE_S = 15 * 60      # the stale-cache alarm's limit (watchdog.gh_stale_tick)

def cache_stale(cache, now):
    """True when the cache copy carries a `ts` older than 15 min (a copy without `ts`, as in tests, counts as fresh)."""
    ts = (cache or {}).get("ts")
    return isinstance(ts, (int, float)) and now - ts > CACHE_STALE_S

BACKFILL = ("F2", "F3", "F4", "F6", "F8", "T1", "Q1", "C6")     # the metrics that read only stats.jsonl / usage_hist

def backfill_rows(events, hist, now, days=8):
    """Hourly rollup rows rebuilt from the events and usage samples that exist, so baselines are usable after day 1."""
    out, end = [], now - now % HOUR
    for h in range(int(end - days * DAY), int(end), HOUR):
        ctx = {"now": h + HOUR, "events": [e for e in events if e.get("ts", 0) <= h + HOUR], "hist": [x for x in hist if x.get("at", 0) <= h + HOUR], "ready": [], "cfg": {}}
        for id in BACKFILL:
            try: v = norm(SPECS[id], SPECS[id]["fn"](ctx))[0]
            except Exception: v = None
            if v is not None: out.append({"hour": h, "id": id, "p50": v, "p95": v, "min": v, "max": v, "n": 1})
    return out

# ---------- external reads (H3): Actions runs and the live site, both rate-limited and budget-guarded ----------
SLIM = ("id", "name", "head_branch", "head_sha", "event", "status", "conclusion", "run_attempt", "created_at", "run_started_at", "updated_at")

def fetch_runs(st, now, repo, gh, allow, every=RUNS_EVERY_S):
    """The newest Actions runs, ONE read per `every` s, none when the GitHub budget is low (budget.allow('health')). -> list (cached between reads)."""
    if now - st.get("runs_at", 0) < every: return st.get("runs") or []
    ok, why = allow("health")
    if not ok: st["runs_skip"] = why; return st.get("runs") or []
    st["runs_at"] = now; st.pop("runs_skip", None)
    try:
        runs = []
        for page in range(1, RUNS_MAX_PAGES + 1):     # #2027: Q2 is a 24 h rate, so read every page back to 25 h (the newest 100 were only ~20 min)
            got = (json.loads(gh(f"repos/{repo}/actions/runs?per_page=100&page={page}")) or {}).get("workflow_runs") or []
            runs += [{k: r.get(k) for k in SLIM} for r in got]
            if len(got) < 100 or iso(got[-1].get("created_at")) < now - RUNS_WINDOW_S: break
        st["runs"] = [r for r in runs if r.get("name") in (TEST_WORKFLOW, DEPLOY_WORKFLOW)]; st.pop("runs_err", None)
    except Exception as e: st["runs_err"] = repr(e)[:200]
    return st.get("runs") or []

FLAKY_LOOKUPS = 5      # re-run runs read per tick at most (the 14-commit backlog fills over a few ticks)
TIME_LIMIT_NOTE = "exceeded the maximum execution time"      # GitHub's annotation on a job over timeout-minutes (the job itself shows `cancelled`)

def over_time_limit(gh, repo, job):
    """A `timed_out` job, or a `cancelled` one annotated as over its limit (a cancel by a newer request is not). Raises when the read fails."""
    if job.get("conclusion") == "timed_out": return True
    if job.get("conclusion") != "cancelled": return False
    return any(TIME_LIMIT_NOTE in (a.get("message") or "") for a in json.loads(gh(f"repos/{repo}/check-runs/{job['id']}/annotations")) or [])

def flaky_cause(gh, repo, run):
    """The job + step that failed in attempt 1 of a re-run `tests` run (job and step NAMES only, no logs, no play data). A real job wins over the final
    gate job `tests` (it only echoes another job's result). -> {"job", "step"}, or None = not flaky (#2160: no failed job and no job over its time limit:
    a green re-run, or cancelled by a newer request). Raises when a read fails."""
    jobs = (json.loads(gh(f"repos/{repo}/actions/runs/{run['id']}/attempts/1/jobs?per_page=100")) or {}).get("jobs") or []
    gates = (TEST_WORKFLOW, f"{TEST_WORKFLOW}-draft")
    bad = [j for j in jobs if j.get("conclusion") == "failure"]
    j = next((j for j in bad if j.get("name") not in gates), None) or next((j for j in jobs if over_time_limit(gh, repo, j)), None)
    if not j and not any(x.get("conclusion") == "cancelled" for x in jobs): j = bad[0] if bad else None      # the gate failed by itself
    if not j: return None
    step = next((x.get("name") for x in j.get("steps") or [] if x.get("conclusion") in ("failure", "timed_out", "cancelled")), None)
    return {"job": j.get("name") or "?", "step": step or "?"}

def flaky_update(st, runs, now, gh=None, repo=None, allow=None):
    """A commit whose tests passed only on a re-run (run_attempt >= 2, success) counts once; kept 7 days. -> {sha: ts}.
    #2160: with `gh` attempt 1 is read once per run (budget-guarded). Flaky: its failed job + step is kept in st["flaky_why"] {sha: {job, step}}, dropped
    with its commit after 7 days. Not flaky (flaky_cause -> None): the run goes to st["flaky_no"] {run id: ts} and the commit is not counted, unless another
    re-run of it failed. A failed or skipped read leaves the commit counted; the run waits in st["flaky_todo"] {run id: sha} and is retried on a later
    tick, also after it left the recent-run list."""
    fl = {k: v for k, v in (st.get("flaky") or {}).items() if now - v <= 7 * DAY}
    no = {k: v for k, v in (st.get("flaky_no") or {}).items() if now - v <= 7 * DAY}
    reruns = [r for r in runs or [] if r.get("name") == TEST_WORKFLOW and (r.get("run_attempt") or 1) >= 2 and r.get("conclusion") == "success"]
    for r in reruns:
        if r.get("head_sha") not in fl and str(r.get("id")) not in no: fl[r["head_sha"]] = now
    why = {k: v for k, v in (st.get("flaky_why") or {}).items() if k in fl}
    todo = dict(st.get("flaky_todo") or {})
    todo.update({str(r["id"]): r["head_sha"] for r in reruns if r.get("id") and str(r["id"]) not in no})
    todo = {k: v for k, v in todo.items() if v in fl and v not in why}
    st["flaky"], st["flaky_why"], st["flaky_no"], st["flaky_todo"] = fl, why, no, todo
    if gh and repo:
        for rid, sha in list(todo.items())[:FLAKY_LOOKUPS]:
            if rid not in todo: continue
            if allow and not allow("health")[0]: break
            try: cause = flaky_cause(gh, repo, {"id": rid})
            except Exception:
                todo[rid] = todo.pop(rid)      # to the back of the queue: a read that keeps failing must not hold up the others
                continue
            del todo[rid]
            if cause:
                why[sha] = cause
                for k in [k for k, v in todo.items() if v == sha]: del todo[k]
            else:
                no[rid] = now
                if sha not in todo.values(): fl.pop(sha, None)
    return fl

def flaky_text(st):
    """One line for the retro: how many flaky commits failed in which job / step. '' when none."""
    fl, why = st.get("flaky") or {}, st.get("flaky_why") or {}
    if not fl: return ""
    n, left = {}, 0
    for k in fl:
        w = why.get(k)
        if w: n[f"{w['job']} / {w['step']}"] = n.get(f"{w['job']} / {w['step']}", 0) + 1
        else: left += 1
    parts = [f"{c}x {k}" for k, c in sorted(n.items(), key=lambda x: (-x[1], x[0]))]
    if left: parts.append(f"{left} commit{'s' if left > 1 else ''}, cause not recorded")
    return "Q6 flaky causes: " + ", ".join(parts)

def flaky_line_now(runs=None):
    """#2246: the flaky-cause line (count by job + step) for the night report, read from the health state; '' when none."""
    try: return flaky_text(load_state(hdir(runs)).get("track") or {})      # #6573: tick() keeps the trackers under `track`
    except Exception as e: return f"Q6 flaky causes: unavailable ({e!r})"

def probe_site(st, now, url, http):
    """One GET of the site root per 5 min; the last 3 probes are kept (G1). `http(url)` returns the status, or (status, ttfb_s, total_s): the timing of
    that SAME request is kept in `site_hist` (last 12 = 1 h) for the game-health check S3 (#1069 G7: no second request). A failure is counted only when
    CONTROL_URL answers (#4766: this PC offline is not a site outage). -> the probes, or None when not due or not counted."""
    if now - st.get("probe_at", 0) < PROBE_EVERY_S: return None
    st["probe_at"] = now
    row = {"t": now}
    ok = False
    for _try in (1, 2):   # #4766: one transient blip (timeout, reset) is retried at once, so it does not turn G1 red
        try:
            res = http(url); status, tm = (res[0], res[1:3]) if isinstance(res, tuple) else (res, ())
            ok = status == 200
            if ok and len(tm) == 2: row.update(ttfb=round(float(tm[0]), 3), ms=round(float(tm[1]), 3))
        except Exception: ok = False
        if ok: break
    if not ok:   # #4766: no answer from the control host either = the probing PC is offline (sleep, wifi drop), not the site: not counted
        try: http(CONTROL_URL)
        except urllib.error.HTTPError: pass   # an HTTP error status (403 rate limit, 5xx) is still an answer: the network is up, the failure counts
        except Exception: return None
    row["ok"] = ok
    st["probes"] = ((st.get("probes") or []) + [{"t": now, "ok": ok}])[-3:]
    st["site_hist"] = ((st.get("site_hist") or []) + [{"t": now, "ok": ok, **{k: row[k] for k in ("ttfb", "ms") if k in row}}])[-12:]
    return st["probes"]

def _http(url):
    t0 = time.time()
    with __import__("ghcache").waiting("http health probe"), urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "health-probe"}), timeout=5) as r:
        first = r.read(1); ttfb = time.time() - t0; r.read()
        return r.status, ttfb, time.time() - t0

# ---------- the real sources (each part isolated: a missing file or a failing read leaves only its own metrics grey) ----------
def _json(path):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8")); return d
    except (OSError, ValueError): return None

def _beat(path):
    try: return float(Path(path).read_text(encoding="utf-8").strip())
    except (OSError, ValueError): return None

def _git(args):
    G = __import__("ghcache")
    with G.waiting("git " + " ".join(args[:1]), G.kind_of(["git", *args])): r = subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, cwd=str(HERE), creationflags=__import__("runner").no_window())
    return r.stdout if r.returncode == 0 else ""

def _commits(out):
    res = []
    for l in out.splitlines():
        t, _, s = l.partition("\t")
        if t.isdigit(): res.append({"ts": int(t), "subject": s})
    return res

def _game_paths():
    """The game's path prefixes from projects.toml (#956: no project data in tools), as deploy_watch reads them."""
    import deploy_watch
    return list(deploy_watch._game_prefixes())

def _game_repo():
    try:
        sys.path.insert(0, str(HERE.parent)); import projects as P
        return next((p.get("repo") for p in P.projects().values() if p.get("kind") == "game"), None)
    except Exception: return None

def undeployed(git, sha, paths):
    """Commit times for pending shipped changes, or None when their history is unavailable."""
    if not git(["rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}"]).strip(): return None
    helper = HERE.parent.parent / "oren2" / "ci" / "deploy_ci.py"  # game-tree-optional: G2 is unknown when the helper is absent
    if not helper.is_file():
        return None
    sys.path.insert(0, str(helper.parent))
    try:
        from deploy_ci import shipped_file
    except ImportError:
        return None
    finally:
        sys.path.pop(0)
    out = git(["log", "--first-parent", "--diff-merges=first-parent", "--no-renames",
               "--format=%x00commit:%ct", "--name-only", "-z", f"{sha}..main", "--", *paths, "tools/console/"])
    records = re.split(r"(?:^|\0)commit:(\d+)\0", out)
    return [int(ts) for ts, files in zip(records[1::2], records[2::2])
            if any(shipped_file(path.lstrip("\n")) for path in files.split("\0"))]


def ready_numbers(cache, R=None):
    """Startable issues: the runner's own gate and ready rule when it can be loaded, else the plain label rule."""
    open_ = [{**i, "labels": [l["name"] if isinstance(l, dict) else l for l in i.get("labels") or []]} for i in (cache or {}).get("open") or []]
    try:
        R = R or __import__("runner")
        issues, _ = R.gate(open_)
        return [i["number"] for i in R.ready_issues(issues)]
    except Exception:
        return [i["number"] for i in open_ if "ready-for-agent" in i["labels"] and not set(i["labels"]) & ({"in-progress", "ready-for-human"} | NL.HELD | NL.NO_LANE)]

_AUTO_REOPEN = ("Canary:", "Health:", "Health regression:", "Repeated runner failure:", "Main red for 30+ minutes")   # issues the canary / health filer / trends / main_red reopen on purpose

def track(st, ctx, now):
    """Update the small trackers kept in state.json (first-seen times and rolling lists) from the cache; copy them into ctx."""
    ca = ctx.get("cache") or {}
    def seen(key, nums, prune_s):
        d = {int(k): v for k, v in (st.get(key) or {}).items()}
        for n in nums: d.setdefault(n, now)
        st[key] = {str(k): v for k, v in d.items() if k in nums or now - v < prune_s}
        return {int(k): v for k, v in st[key].items()}
    ctx["ready_seen"] = seen("ready_seen", set(ctx.get("ready") or []), 3 * DAY)
    ctx["blocked_seen"] = seen("blocked_seen", {i["number"] for i in ca.get("open") or [] if {"blocked"} <= labels(i) and "ready-for-human" not in labels(i)}, DAY)
    ctx["dirty_seen"] = seen("dirty_seen", {p["number"] for p in ca.get("prs") or [] if _open_pr(p) and not _owner_waiting(ca, p) and (p.get("mergeable") == "CONFLICTING" or p.get("mergeStateStatus") == "DIRTY")}, DAY)
    if "open" in ca:      # an issue seen closed and open again later = reopened
        closed = {int(k): v for k, v in (st.get("seen_closed") or {}).items()}
        reop = [entry if isinstance(entry, dict) else {"ts": entry, "issue": None}
                for entry in st.get("reopened") or [] if now - _reopen_time(entry) <= 7 * DAY]
        marks = {e.get("issue"): e.get("ts", 0) for e in ctx.get("events") or [] if e.get("event") == "reopen"}   # #4213: the runner's own reopens (stats.mark_reopen): back in the flow, not a regression
        for i in ca.get("open") or []:
            if i["number"] in closed:
                since = closed.pop(i["number"])
                if not (i.get("title") or "").startswith(_AUTO_REOPEN) and not (i["number"] in marks and marks[i["number"]] >= since - HOUR): reop.append({"ts": now, "issue": i["number"]})   # #1865: by-design reopens are not regressions; an HOUR of slack: a stale cache shows "closed" after the reopen
        for i in ca.get("closed") or []:
            closed.setdefault(i["number"], now)
        st["seen_closed"] = {str(k): v for k, v in list(closed.items())[-1000:]}; st["reopened"] = reop
        ctx["reopened"] = reop
    return ctx

CLOSES_KEEP_S = 60 * DAY      # a task reopened later than this keeps its first start

def note_closes(st, cache, now):
    """#6573: remember every close time of the closed issues in the GitHub cache copy (an open issue no longer shows it), so F2-F4 can tell a reopened task's
    new cycle. All closes of an issue, not the last one: the close by its merge must not hide the close before it. -> {issue: [times]}"""
    d = {int(n): set(ts) for n, ts in (st.get("closes") or {}).items()}
    for i in (cache.get("closed") or []) + (cache.get("closed_history") or []):
        t = iso(i.get("closedAt"))
        if t: d.setdefault(i["number"], set()).add(t)
    d = {n: sorted(t for t in ts if now - t < CLOSES_KEEP_S) for n, ts in d.items()}
    st["closes"] = {str(n): ts for n, ts in d.items() if ts}
    return d

def snapshot(now, runs, st, cache=None, gh=None, http=None, allow=None, git=None, conf=None, R=None):
    """The ctx of one tick, read from the existing state files. Every part is isolated; a part that fails is listed in ctx['_errors'] and its metrics stay grey."""
    runs = Path(runs or RUNS)
    if conf is None:
        try: conf = localcfg.load(HERE)   # #1837
        except Exception: conf = {}
    ctx, errs = {"now": now, "cfg": load_cfg(conf)}, {}
    def part(name, fn):
        try: fn()
        except Exception as e: errs[name] = repr(e)[:200]
    def p_events(): ctx["events"] = stats.read_events(runs / "stats.jsonl")
    def p_cache():
        ctx["cache"] = cache if cache is not None else _json(runs / "gh_cache.json")
        if cache_stale(ctx["cache"], now): ctx["cache_stale"], ctx["cache"] = True, None      # #3658: nothing below reads, tracks or resets from the old copy
        ctx["ready"] = ready_numbers(ctx["cache"], R) if ctx["cache"] else []
        if ctx["cache"]: track(st, ctx, now)
    def p_closes(): ctx["closes"] = note_closes(st, ctx.get("cache") or {}, now)      # also with a stale copy (F3 reads no cache): what is remembered counts
    def p_lanes():
        if ctx.get("cache_stale"): return      # #3658: trackers neither updated nor reset
        Rr = R or __import__("runner")
        cache = ctx.get("cache") or {}
        iss = [{**i, "labels": labels(i)} for i in cache.get("open") or []]
        import lane_count      # #3574: the ONE lane count, the runner pass's own (what it starts, what it logs as busy): lane_count.holders
        busy = len(lane_count.held(iss, runs, now, cache.get("prs"), off_lane=getattr(Rr, "off_lane", None), canary_slot=getattr(Rr, "CANARY_SLOT", 0) > 0))
        allowed = Rr.total_lanes()
        ctx["lanes_allowed"], ctx["lanes_busy"] = allowed, busy
        _dh = []
        def day_held():      # #4870: governor.json read + day_limit_held once for F1 and C2
            if not _dh:
                import ready_hold
                _dh.append(ready_hold.day_limit_held(_json(runs / "governor.json"), busy))
            return _dh[0]
        free = bool(allowed) and busy < allowed      # #1832 (one rule for F1 and F5): no free lane (brake, lanes=0/full) = nothing is waiting for the runner, the clock restarts
        rf = {int(k): v for k, v in (st.get("ready_free") or {}).items()}
        rdy = set(ctx.get("ready") or [])
        sp = ready_split(ctx.get("cache"), R) if rdy and free else None      # #2712: F1 clock only for work that can really start (owner / core held ready issues are not a wait)
        if sp is not None:
            if not sp["startable"]: ctx["lanes_held"] = __import__("ready_hold").text(sp)      # #3574: C1 names who holds the ready work
            rdy = set(sp["startable"])
        if rdy and free:
            if day_held(): rdy = set()      # #2712 (19 Dec step): the daily budget stops the start (C2 rule #4429): not a wait, the clock restarts
            else: rdy = set(queue_head(rdy, iss, allowed - busy, Rr))      # #1832: only as many tasks as there are free lanes wait on the runner; the rest wait their turn
        for n in rdy:
            if free: rf.setdefault(n, now)
            else: rf.pop(n, None)
        st["ready_free"] = {str(k): v for k, v in rf.items() if k in rdy}
        ctx["ready_free"] = {k: v for k, v in rf.items() if k in rdy}
        rfs = {int(k): v for k, v in (st.get("ready_free_seen") or {}).items()}      # #3161: kept 3 days so F4 still knows it after the issue starts
        for n in ctx["ready_free"]: rfs[n] = rf[n]      # follows the restarted F1 clock while ready; last value stays after the start
        st["ready_free_seen"] = {str(k): v for k, v in rfs.items() if now - v < 3 * DAY}
        ctx["ready_free_seen"] = {k: v for k, v in rfs.items() if now - v < 3 * DAY}
        blk = {i["number"] for i in (ctx.get("cache") or {}).get("open") or [] if "blocked" in labels(i) and "ready-for-human" not in labels(i)}
        bf = {int(k): v for k, v in (st.get("blocked_free") or {}).items()}
        for n in blk:
            if free: bf.setdefault(n, now)
            else: bf.pop(n, None)
        st["blocked_free"] = {str(k): v for k, v in bf.items() if k in blk}
        ctx["blocked_free"] = {k: v for k, v in bf.items() if k in blk}
        idle = [t for t in st.get("idle_ticks") or [] if now - t <= DAY]
        held = [x for x in st.get("idle_held") or [] if now - x[0] <= DAY]
        if free and ctx.get("ready"):
            sp = sp or ready_split(ctx.get("cache"), R)      # #2724: only work that can really start is an idle minute; the rest is named by its holder
            if (sp is None or sp["startable"]) and day_held(): held += [[now, "day"]]      # #4429: the day limit stops the start (a free floor lane still counts as idle)
            elif sp is None or sp["startable"]: idle.append(now)
            else: held += [[now, "owner" if sp["owner"] else "core"]]
        st["idle_ticks"] = ctx["idle_ticks"] = idle
        st["idle_held"] = ctx["idle_held"] = held
    def p_hist():
        try: ctx["hist"] = [json.loads(l) for l in (runs / "usage_hist.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        except OSError: ctx["hist"] = []
        ctx["baseline"] = {"C6": baseline(hdir(runs), "C6", now)}
    def p_files():
        ctx["usage_alarms"] = _json(runs / "usage_alarms.json")
        ctx["pc"] = _json(runs / "pc.json")
        ch = _json(runs / "control_health.json")                       # no file / no roles = no data (grey), not "0 alive"
        if ch and ch.get("roles"): ctx["control_alive"] = len(ch["roles"])
        ctx["control_expected"] = int(((conf or {}).get("health_control_roles")) or 4) - len(__import__("inspector_off").away())      # #6835
        beats = {"watchdog": _beat(runs / "watchdog.beat"), "health": _beat(runs / "health" / "health.beat")}
        ctx["beat_age"] = {k: now - v for k, v in beats.items() if v is not None}
        ps = _json(runs / "pass_start.json")
        if ps and ps.get("ts"): ctx["pass_age_min"] = (now - max(ps["ts"], ps.get("live_at") or 0)) / 60      # #1808: a pass seen live is alive
    def p_gov():      # #3534: the governor holds 0 lanes on purpose: the same excuse as the watchdog's check_lanes (pass_failed), only I2 reads it
        Rr = R or __import__("runner"); gv = _json(runs / "governor.json") or {}
        ctx["gov_zero"] = bool(gv) and bool(Rr.budget_zero.held(gv, now) or Rr.pace_brake_held(gv, now) or Rr.night_zero_held(gv, now))
    def p_lock():
        R_ = R or __import__("runner"); info = R_.FileLock("pass").info()      # pass.lock (#1067 pass_lock_tick), not the merge lock
        ctx["lock_min"] = (now - info[2]) / 60 if info and R_.pid_alive(info[0]) else 0.0
    def p_budget():
        import budget
        lv = budget.level(None, now); ctx["budget_level"], ctx["rate_limited"] = lv, lv == "critical"
        crit = [t for t in st.get("crit_ticks") or [] if now - t <= DAY]
        if lv == "critical": crit.append(now)
        st["crit_ticks"] = ctx["crit_ticks"] = crit
    def p_canary():
        cs = _json(runs / "canary.json") or {}
        hist = [tuple(x) for x in st.get("canary_hist") or []]
        for t, ok in ((cs.get("last_ok"), True), ((cs.get("fail") or {}).get("at"), False)):
            if t and (t, ok) not in hist: hist.append((t, ok))
        hist = sorted(hist)[-20:]
        st["canary_hist"] = ctx["canary_hist"] = [list(x) for x in hist]
    def p_owner():
        import owner_q
        qn = (_json(runs / "owner_q.json") or {}).get("issue")
        cm = next((i.get("comments") or [] for i in (ctx.get("cache") or {}).get("open") or [] if i.get("number") == qn), None)
        if cm is None: return
        ctx["owner_open"] = [max(0, now - iso(q.get("at"))) for q in owner_q.open_questions(cm)]
        ans = {}
        for c in cm:
            r = owner_q.record_answer(c.get("body") or "")
            if r and r[0] not in ans: ans[r[0]] = iso(c.get("createdAt"))
        ask = {}
        for c in cm:
            m = owner_q.KEY_RE.search(c.get("body") or "")
            if m and m[1] not in ask: ask[m[1]] = iso(c.get("createdAt"))
        ctx["owner_answers"] = [ans[k] - ask[k] for k in ans if k in ask and ans[k] >= ask[k] and now - ans[k] <= 7 * DAY]
    def p_git():
        g = git or _git
        ctx["main_commits"] = _commits(g(["log", "-n", "400", "--since=8.days.ago", "--format=%ct%x09%s", "main"]) or g(["log", "-n", "400", "--since=8.days.ago", "--format=%ct%x09%s"]))
    def p_gh():
        R_ = R or __import__("runner")
        if allow is None: import budget as B; al = B.allow
        else: al = allow
        gh_ = gh or (lambda path: (lambda rc_out: rc_out[1] if rc_out[0] == 0 else (_ for _ in ()).throw(RuntimeError(rc_out[1][:120])))(R_.run(["gh", "api", path])))
        ctx["runs"] = fetch_runs(st, now, R_.REPO, gh_, al)
        ctx["flaky"] = flaky_update(st, ctx["runs"], now, gh=gh_, repo=R_.REPO, allow=al)
    def p_deploy():
        """Q8, G2, G3 from gh_cache `deploys` (no extra call) + the deploy-workflow runs; G2 = game commits after the deployed sha (git)."""
        if ctx.get("cache_stale"): return      # #3658
        deps = (ctx.get("cache") or {}).get("deploys") or {}
        game = _game_repo()
        ctx["deploy_states"] = deploy_states(deps, game if game in deps else None)
        pct = parse_voice_missing(voice_line(deps))
        if pct is not None: st["audio_pct"] = pct                         # a commit without the line keeps the last good value
        ctx["audio_pct"] = st.get("audio_pct")
        sha = deployed_sha(deps, ctx.get("runs"), game if game in deps else None)
        ctx["game_pending"] = undeployed(git or _git, sha, _game_paths()) if sha else None
    def p_site():
        url = conf.get("health_site_url")
        if url: probe_site(st, now, url, http or _http)
        ctx["probes"] = st.get("probes") or []
        ctx["site_hist"] = st.get("site_hist") or []
    for name, fn in (("events", p_events), ("cache", p_cache), ("closes", p_closes), ("lanes", p_lanes), ("hist", p_hist), ("files", p_files), ("gov", p_gov), ("lock", p_lock), ("budget", p_budget),
                     ("canary", p_canary), ("owner", p_owner), ("git", p_git), ("gh", p_gh), ("deploy", p_deploy), ("site", p_site)):
        part(name, fn)
    ctx["sust"] = {k: v for k, v in (st.get("sust") or {}).items()}
    ctx["_errors"] = errs
    return ctx

# ---------- tick ----------
def load_state(d): return _json(Path(d) / "state.json") or {}

def tick(now=None, runs=None, snap=None, **kw):
    """One health pass (the watchdog calls it every minute; it runs at most every 5 min). Never raises: a failing snapshot is recorded in
    state.json and health.beat is NOT written then. -> the rows, or None (not due / failed)."""
    now = int(time.time() if now is None else now)
    d = hdir(runs); st = load_state(d)
    if now - st.get("last", 0) < STEP_S - 5: return None
    prev_beat = _beat(d / "health.beat")
    try: (d / "health.running").write_text(str(now), encoding="utf-8")      # #5527: when this tick began: a slow one is told from a silent one
    except OSError: pass
    try:
        trk = st.setdefault("track", {})
        ctx = (snap or snapshot)(now, runs, trk, **kw)
        if prev_beat is not None: ctx.setdefault("beat_age", {})["health"] = now - prev_beat
        rows, errs = collect(ctx)
        if ctx.get("idle_ticks") is not None: st["idle_split"] = idle_split(ctx)      # #2724: C2 minutes by cause + the main cause, in state.json
        st["lanes_held"] = ctx.get("lanes_held", "")      # #3574: text() prints it on the C1 line
        if "sust" in ctx and snap is None: trk["sust"] = ctx["sust"]
        first = not (d / "rollup.jsonl").exists() and not st.get("backfilled")
        if first:
            ev = stats.read_events(Path(runs or RUNS) / "stats.jsonl")
            try: hist = [json.loads(l) for l in (Path(runs or RUNS) / "usage_hist.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
            except (OSError, ValueError): hist = []
            append_rows(d, backfill_rows(ev, hist, now), "rollup.jsonl"); st["backfilled"] = now
        append_rows(d, rows)
        rollup(d, now); prune(d, now)
        ms = st.setdefault("metrics", {})
        for r in rows:
            old = ms.get(r["id"]) or {}
            ms[r["id"]] = {"c": r["c"], "v": r["v"], "since": old["since"] if old.get("c") == r["c"] else now}
        st["last"], st["errors"] = now, {**errs, **{"snapshot:" + k: v for k, v in (ctx.get("_errors") or {}).items()}}
        st.pop("error", None)
        (d / "state.json").write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
        (d / "health.beat").write_text(str(now), encoding="utf-8")      # the END of a successful tick
        return rows
    except Exception as e:
        st["error"] = {"at": now, "what": repr(e)[:300]}
        try: (d / "state.json").write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
        except OSError: pass
        return None

def text(runs=None, conf=None):
    """The latest value and colour of every metric (from state.json), grouped; first line = the overall colour. The last line says when Slack is off on this machine (#5696)."""
    st = load_state(hdir(runs)); ms = st.get("metrics") or {}
    names = {"g": "green", "y": "yellow", "r": "red", "n": "no data"}
    lines = [f"overall: {names[overall([m['c'] for m in ms.values()])]} ({sum(1 for m in ms.values() if m['c'] == 'g')} of {len(ms)} green)"]
    for g in GROUPS:
        for id, spec in SPECS.items():
            if spec["group"] == g and id in ms:
                m = ms[id]; lines.append(f"{id:3} [{m['c']}] {'-' if m['v'] is None else m['v']} {spec['unit']}  {spec['label']}" + (f"; no ready task can start: {st['lanes_held']}" if id == "C1" and st.get("lanes_held") else ""))
    fx = flaky_text(st.get("track") or {})
    if fx: lines.append(fx)
    if conf is None:
        try: conf = localcfg.load(HERE)
        except Exception: conf = {}
    import slack_bridge
    if slack_bridge.conf_here(conf) is None: lines.append("Slack: off on this machine (no tokens in the private folder, or [slack] enabled = false)")
    return "\n".join(lines)

if __name__ == "__main__":
    if sys.argv[1:] == ["--text"]: print(text())
    else: print(__doc__.splitlines()[-1]); sys.exit(2)
