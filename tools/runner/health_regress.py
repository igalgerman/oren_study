"""#1224 System health build 3 (H9, H10 of docs/design/1068-system-health.md, section 7.2 and 7.3): the regression engine. Pure functions on
.runs/health/rollup.jsonl (hourly rows {hour, id, p50, p95, min, max, n}) + one `run()` the health pass calls. Zero Claude tokens, no LLM, no network
of its own, no play data (#786).
H9 live drift: each hour a metric's last 1 h and last 6 h medians are compared with TWO baselines (the same hour of day on the last 5 days, when >= 3
days exist; the rolling 7-day median). Drift = worse than BOTH by more than max(25%, 3 x MAD) in 2 consecutive hours. The cause, first match wins:
PR #n (merged in the window, its paths map to the metric) > config: <key> changed > outside: budget|plan|model mix|model speed > load > unknown.
H10 step change: change point = the best two-level fit of the last 12 h; a step = worse than the 24 h before it by more than max(25%, 3 x MAD) in 2
consecutive hourly checks. The infra PRs merged in [t - 1 h, t + 30 min] are ranked by relevance (PATH_MAP), then closeness; ONE relevant PR = the
suspect, several = no single suspect (all listed, none blamed). Output = ONE neutral issue `Health regression: <id>` (open and closed searched first,
at most 3 new a day, one per metric per day); `express` only when the metric is red and no A action exists (a red metric with an A goes through the
ladder of health_act.py); never for C5 (usage alarms have their own path, #710/#3027). A drift or a step on a GREEN metric files nothing and reopens nothing (#4037, #1879). A drift or a step is never an owner alarm. Revert: use /undo."""
import statistics, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import health as H

HOUR, DAY = 3600, 86400
REL, MAD_K = 0.25, 3
GROUPS = ("FLOW", "THROUGHPUT", "QUALITY", "CAPACITY", "STUCK")      # the groups judged for drift and steps (design 7.3)
NO_ISSUE = {"C5"}                                                      # usage alarms (#710) are sent once by their own path; a regression issue would be a second alarm (#3027, as LADDER_SKIP in health_act.py)
MIN_HOURS = 24                                                         # < 24 h of rollup = no judgement
STEP_WINDOW_H, AFTER_H = 12, 3
PR_BEFORE_S, PR_AFTER_S = HOUR, 30 * 60
CAUSE_WINDOW_S, CONFIG_KEEP_S = 8 * HOUR, DAY
NEW_PER_DAY, PER_METRIC_S = 3, DAY
GOV_KEYS = ("max_core", "max_core_min", "max_core_max", "express_lanes", "local_lanes", "governor_floor", "governor_ceiling", "governor_stop",
            "governor_week_stop", "governor_5h_cap", "governor_reserve", "factory_max_pct")      # the governor inputs whose change is a cause (7.3 item 2)

# path -> the metric ids (or id prefixes) such a change can move (design 7.2: ghcache/budget -> C4 and F, runner -> F and C, watchdog -> I and S, merge -> F3 and Q)
PATH_MAP = {"tools/runner/ghcache.py": ("C4", "F"), "tools/runner/budget.py": ("C4", "F"), "tools/runner/runner.py": ("F", "C"),
            "tools/runner/lanes.py": ("C", "F"), "tools/runner/remote.py": ("S", "F"), "tools/runner/watchdog.py": ("I", "S"),
            "tools/runner/merge.py": ("F3", "Q"), "tools/runner/merge_rules.py": ("F3", "Q"), "tools/runner/conflicts.py": ("S3",),
            "tools/runner/canary.py": ("Q7",), "tools/runner/control_health.py": ("I3",), "tools/runner/stats.py": ("F", "T"),
            "tools/runner/tester.py": ("F",), "tools/runner/governor.py": ("C",)}
INFRA_PREFIX = "tools/runner/"

# ---------- pure helpers ----------
def series(rows, id):
    """{hour start: p50} of one metric."""
    return {r["hour"]: float(r["p50"]) for r in rows if r.get("id") == id and isinstance(r.get("p50"), (int, float)) and "hour" in r}

def mad(xs):
    if not xs: return 0.0
    m = statistics.median(xs)
    return float(statistics.median([abs(x - m) for x in xs]))

def worse_by(direction, cur, base):
    """> 0 = worse. 'low' = lower is better (a rise is worse); 'high' = higher is better (a fall is worse)."""
    return cur - base if direction == "low" else base - cur

# #2162: the smallest rise that counts, per metric. C4 is a 24 h sum with a zero baseline (band 0), so ONE 5-min tick in critical was a "drift"; up to its
# red line (10 min, design section 3) is the budget guard doing its job.
FLOOR = {"C4": 10}

def band(base, xs, id=None): return max(REL * abs(base), MAD_K * mad(xs), FLOOR.get(id, 0))

def relevant(paths, id):
    return any(any(id.startswith(p) for p in PATH_MAP.get(x, ())) for x in paths or [])

def _infra(p): return any(str(x).startswith(INFRA_PREFIX) for x in p.get("paths") or [])

# ---------- H9: drift ----------
def drift(rows, id, direction, now):
    """-> {id, cur1, cur6, base_roll, base_same} when worse than both baselines for the last 2 complete hours, else None."""
    s = series(rows, id)
    if len(s) < MIN_HOURS: return None
    h0, res = now - now % HOUR, None
    for hk in (h0 - 2 * HOUR, h0 - HOUR):
        if hk not in s: return None
        win = [s[h] for h in range(hk - 5 * HOUR, hk + 1, HOUR) if h in s]
        if len(win) < 3: return None
        cur1, cur6 = s[hk], statistics.median(win)
        roll = [v for h, v in s.items() if hk - 7 * DAY <= h < hk - 6 * HOUR]
        if len(roll) < MIN_HOURS: return None
        b_roll = statistics.median(roll)
        bases = [(b_roll, band(b_roll, roll, id))]
        same = [s[hk - k * DAY] for k in range(1, 6) if hk - k * DAY in s]
        b_same = statistics.median(same) if len(same) >= 3 else None
        if b_same is not None: bases.append((b_same, band(b_same, same, id)))
        if not all(worse_by(direction, c, b) > bd for b, bd in bases for c in (cur1, cur6)): return None
        res = {"id": id, "cur1": cur1, "cur6": cur6, "base_roll": b_roll, "base_same": b_same}
    return res

import localcfg
CONFIG_FILE = localcfg.CONFIG
CONFIG_KEY = CONFIG_FILE.name                                          # the change-event key of an edit that moved no governor key

def read_config(path=None):
    """Read config.toml FRESH (never runner.CFG, which is parsed once at import) with the owner's config.local.toml over it (#1837, via localcfg):
    -> (sha256 of the bytes of both files, merged dict); (None, {}) when config.toml is unreadable. An edit of either file changes the hash."""
    import hashlib
    path = Path(path or CONFIG_FILE)
    try: raw = path.read_bytes()
    except OSError: return None, {}
    h = hashlib.sha256(raw)
    try: h.update(b"\0" + path.with_name(localcfg.LOCAL).read_bytes())
    except OSError: pass
    try: conf = localcfg.load_file(path)
    except (OSError, ValueError, UnicodeDecodeError): conf = {}
    return h.hexdigest(), conf

def track_config(st, conf, now, sha=None):
    """Remember the governor inputs and the hash of config.toml (each tick); a changed governor value is a change event {ts, key} kept 24 h; a
    changed hash with no governor key moved is {ts, key: 'config.toml'}. -> the changes in the window [{ts, key}]."""
    cur = {k: (conf or {}).get(k) for k in GOV_KEYS}
    prev, prev_sha = st.get("cfg"), st.get("cfg_sha")
    ch = [c for c in st.get("cfg_changes") or [] if now - c["ts"] < CONFIG_KEEP_S]
    if prev is not None:
        moved = [{"ts": int(now), "key": k} for k in GOV_KEYS if prev.get(k) != cur[k]]
        if not moved and sha and prev_sha and sha != prev_sha: moved = [{"ts": int(now), "key": CONFIG_KEY}]
        ch += moved
    st["cfg"], st["cfg_changes"] = cur, ch
    if sha: st["cfg_sha"] = sha
    return ch

def model_mix_changed(events, now, recent_h=6, before_h=24):
    """Share of runs per model in the last 6 h vs the 24 h before: any model moved by more than 30 points (each side needs >= 5 starts)."""
    def shares(lo, hi):
        ms = [e.get("model") or "?" for e in events if e.get("event") == "start" and lo < e.get("ts", 0) <= hi]
        return {m: ms.count(m) / len(ms) for m in set(ms)} if len(ms) >= 5 else None
    a, b = shares(now - recent_h * HOUR, now), shares(now - (recent_h + before_h) * HOUR, now - recent_h * HOUR)
    return bool(a and b and any(abs(a.get(m, 0) - b.get(m, 0)) > 0.3 for m in set(a) | set(b)))

def model_speed_up(events, now, recent_h=6, before_h=24):
    """A model's median worker time rose by more than 25% while its median PR size (lines) did not rise by more than 25%."""
    per = {}
    for e in sorted(events, key=lambda e: e.get("ts", 0)):
        n, ev = e.get("issue"), e.get("event")
        if ev == "start": per[n] = {"model": e.get("model") or "?", "start": e["ts"]}
        elif n in per and ev == "worker_done" and "wd" not in per[n]: per[n]["wd"] = e["ts"]
        elif n in per and ev == "merged" and isinstance(e.get("lines"), int): per[n]["lines"] = e["lines"]
    def pick(lo, hi, model):
        r = [p for p in per.values() if p["model"] == model and "wd" in p and lo < p["wd"] <= hi]
        return [(p["wd"] - p["start"], p.get("lines")) for p in r]
    for model in {p["model"] for p in per.values()}:
        a, b = pick(now - recent_h * HOUR, now, model), pick(now - (recent_h + before_h) * HOUR, now - recent_h * HOUR, model)
        if len(a) < 3 or len(b) < 3: continue
        ta, tb = statistics.median(x[0] for x in a), statistics.median(x[0] for x in b)
        la, lb = [x[1] for x in a if x[1] is not None], [x[1] for x in b if x[1] is not None]
        if not la or not lb: continue                                  # no size known = not claimed
        if tb > 0 and ta > tb * (1 + REL) and statistics.median(la) <= statistics.median(lb) * (1 + REL): return True
    return False

def outside_signals(info, events, now):
    """The 'outside: ...' causes that are on right now, in the order of the design: budget, plan, model mix, model speed."""
    out = []
    if info.get("budget_prev") and info.get("budget") and info["budget_prev"] != info["budget"]: out.append("budget")
    if info.get("plan_changed"): out.append("plan")
    if model_mix_changed(events, now): out.append("model mix")
    if model_speed_up(events, now): out.append("model speed")
    return out

def worse_before(rows, id, direction, ts):
    """#3522: True when the metric was already worse than its 7-day baseline (by the drift band) in the last complete hour before `ts`: a PR merged
    after that cannot be the cause. No data for that hour = not judged (False)."""
    s = series(rows, id)
    hk = ts - ts % HOUR - HOUR
    if hk not in s: return False
    roll = [v for h, v in s.items() if hk - 7 * DAY <= h < hk - 6 * HOUR]
    if len(roll) < MIN_HOURS: return False
    b = statistics.median(roll)
    return worse_by(direction, s[hk], b) > band(b, roll, id)

def drift_cause(id, ctx):
    """First match wins: PR > config > outside > load > unknown. A PR counts only if the metric was not yet worse in the hour before it merged
    (needs ctx rows + dir; #3522) and, for a step change, it merged no later than the change point (ctx before)."""
    now = ctx.get("now", time.time())
    rows, direction, upto = ctx.get("rows"), ctx.get("dir"), ctx.get("before")
    prs = [p for p in ctx.get("prs") or [] if _infra(p) and now - CAUSE_WINDOW_S <= p.get("ts", 0) <= now and relevant(p.get("paths"), id)
           and (upto is None or p["ts"] <= upto) and not (rows is not None and direction and worse_before(rows, id, direction, p["ts"]))]
    if prs: return "PR #" + str(max(prs, key=lambda p: p["ts"])["number"])
    cfg = [c for c in ctx.get("config_changes") or [] if now - c["ts"] < CONFIG_KEEP_S]
    if cfg: return f"{CONFIG_KEY} changed" if cfg[-1]["key"] == CONFIG_KEY else f"config: {cfg[-1]['key']} changed"
    if ctx.get("outside"): return "outside: " + ctx["outside"][0]
    if ctx.get("load"): return "load"
    return "unknown"

# ---------- H10: step change ----------
def step_change(rows, id, direction, now):
    """The best two-level fit of the last 12 complete hours -> {id, t, before, after} when the level after t is worse than the 24 h before it by more
    than max(25%, 3 x MAD), else None. At least 2 hours after t (the median of the 3 h after it)."""
    s = series(rows, id)
    if len(s) < MIN_HOURS: return None
    h0 = now - now % HOUR
    hrs = [h0 - k * HOUR for k in range(STEP_WINDOW_H, 0, -1)]
    if any(h not in s for h in hrs): return None
    v = [s[h] for h in hrs]
    def sse(xs):
        m = sum(xs) / len(xs); return sum((x - m) ** 2 for x in xs)
    k = min(range(1, len(v)), key=lambda k: sse(v[:k]) + sse(v[k:]))
    t = hrs[k]
    after = [s[h] for h in range(t, t + AFTER_H * HOUR, HOUR) if h in s and h < h0]
    before = [s[h] for h in range(t - DAY, t, HOUR) if h in s]
    if len(after) < 2 or len(before) < MIN_HOURS // 2: return None
    b, a = statistics.median(before), statistics.median(after)
    if worse_by(direction, a, b) > band(b, before, id): return {"id": id, "t": t, "before": b, "after": a}
    return None

def confirm_step(st, id, step, now):
    """A step counts after TWO consecutive hourly checks that find the same change point (+-1 h). -> the step when confirmed, else None."""
    pend = st.setdefault("step_pending", {})
    if step is None: pend.pop(id, None); return None
    p = pend.get(id)
    if p and abs(p["t"] - step["t"]) <= HOUR and HOUR // 2 <= now - p["at"] <= 2 * HOUR:
        pend.pop(id, None); return step
    pend[id] = {"t": step["t"], "at": int(now)}
    return None

def match_prs(id, t, prs):
    """The infra PRs merged in [t - 1 h, t + 30 min]. -> {suspects (relevant, closest first), others (infra, not relevant), single (the one suspect or None)}."""
    inw = sorted((p for p in prs or [] if _infra(p) and t - PR_BEFORE_S <= p.get("ts", 0) <= t + PR_AFTER_S), key=lambda p: (abs(p["ts"] - t), p["number"]))
    sus = [p for p in inw if relevant(p.get("paths"), id)]
    return {"suspects": sus, "others": [p for p in inw if p not in sus], "single": sus[0] if len(sus) == 1 else None}

def daily_moves(rows, dirs, now, top=5):
    """The 'worse / better since yesterday' part of the daily line (design 7.4): the 5 largest moves of the last 24 h median vs the same window a day
    before, each past 25%. Hebrew; 'ללא שינוי' when none passes."""
    h0 = now - now % HOUR
    moves = []
    for id, d in dirs.items():
        s = series(rows, id)
        a = [v for h, v in s.items() if h0 - DAY <= h < h0]
        b = [v for h, v in s.items() if h0 - 2 * DAY <= h < h0 - DAY]
        if len(a) < 6 or len(b) < 6: continue
        ma, mb = statistics.median(a), statistics.median(b)
        if mb == 0: continue
        pct = (ma - mb) / abs(mb)
        if abs(pct) > REL: moves.append((abs(pct), id, pct, worse_by(d, ma, mb) > 0))
    moves.sort(reverse=True)
    top_ = moves[:top]
    fmt = lambda m: f"{m[1]} {m[2] * 100:+.0f}%"
    w, b = [fmt(m) for m in top_ if m[3]], [fmt(m) for m in top_ if not m[3]]
    if not w and not b: return "ללא שינוי"
    return "; ".join(x for x in (("הידרדרו: " + ", ".join(w)) if w else "", ("השתפרו: " + ", ".join(b)) if b else "") if x)

def default_dirs():
    return {i: sp["dir"] for i, sp in H.SPECS.items() if sp["group"] in GROUPS}

def merged_prs(git, cache, now, days=2):
    """The PRs merged to main in the last `days` days: [{number, sha, ts, paths, subject, labels, issues}] from `git log` (squash subjects end with (#n));
    labels and closing issues come from the gh cache when it has the PR."""
    import re
    out = git(["log", f"--since={days}.days.ago", "--name-only", "--format=%x01%H%x09%ct%x09%s", "main"]) or ""
    byn = {p.get("number"): p for p in (cache or {}).get("prs") or []}
    prs = []
    for blk in out.split("\x01")[1:]:
        head, *files = blk.splitlines()
        sha, ct, subj = (head.split("\t", 2) + ["", ""])[:3]
        m = re.search(r"\(#(\d+)\)\s*$", subj)
        if not m or not ct.isdigit(): continue
        n = int(m[1]); c = byn.get(n) or {}
        prs.append({"number": n, "sha": sha, "ts": int(ct), "paths": [f.strip() for f in files if f.strip()], "subject": subj,
                    "labels": [l.get("name") if isinstance(l, dict) else l for l in c.get("labels") or []],
                    "issues": [i.get("number") for i in c.get("closingIssuesReferences") or [] if isinstance(i, dict) and i.get("number")]})
    return prs

# ---------- the neutral issue ----------
def make_filer(gh, repo):
    """filer(id, title, body, express) -> (how, number): health_act.file_express with the key `Health regression: ` (open and closed searched first)."""
    import health_act as HA
    def filer(id, title, body, express):
        labels = ("express", "P1", "pack") if express else ("pack", "P2")
        return HA.file_express(id, title, body, gh, repo, key="Health regression: ", labels=labels)
    return filer

EVIDENCE_ROWS, BODY_MAX = 48, 5600                                     # #4898: < 6000 with room for the Acceptance block file_express adds on create

def _num(x):
    if isinstance(x, (int, float)): return f"{x:.6g}" if abs(x) < 1e6 else f"{x:.0f}"   # #4870: large values as plain integers, never 1.23457e+08
    return str(x if x is not None else "")

def evidence_rows(rows, id, k=EVIDENCE_ROWS):
    """#4898: this metric's last k hourly rollup rows, newest first, as table lines '| hour | p50 | max | n |' (numbers only, no play data)."""
    mine = sorted((r for r in rows or [] if r.get("id") == id and isinstance(r.get("hour"), (int, float))), key=lambda r: r["hour"], reverse=True)[:k]
    return [f"| {time.strftime('%Y-%m-%d %H:%M', time.gmtime(r['hour']))} | {_num(r.get('p50'))} | {_num(r.get('max'))} | {_num(r.get('n'))} |" for r in mine]

def _body(id, kind, m, cause=None, step=None, match=None, rows=None):
    lab = (H.SPECS.get(id) or {}).get("label", "")
    lines = [f"System health (#1068): metric {id} ({lab}) moved the wrong way ({kind}). Current value {m.get('v')}, colour {m.get('c')}. Numbers only, no play data."]
    if step:
        lines.append(f"Change point {time.strftime('%Y-%m-%d %H:%M', time.gmtime(step['t']))} UTC: median {step['before']:.3g} before (24 h), {step['after']:.3g} after (up to 3 h). Seen in 2 hourly checks.")
        mt = match or {}
        sus = mt.get("suspects") or []
        if len(sus) == 1: lines.append(f"Suspect (one relevant infra PR merged within [t - 1 h, t + 30 min]): #{sus[0]['number']}.")
        elif sus: lines.append("no single suspect; relevant infra PRs in the window, none blamed: " + ", ".join(f"#{p['number']}" for p in sus) + ".")
        else: lines.append("No relevant infra PR in the window." + (" Other infra PRs there: " + ", ".join(f"#{p['number']}" for p in mt.get("others") or []) + "." if mt.get("others") else ""))
    if cause: lines.append(f"Likely cause: {cause}.")
    tbl = evidence_rows(rows, id)
    tail = "Find the cause and fix it once, or say it is expected. Evidence: the table above (more detail: .runs/health on the PC)."
    def text(t):
        ev = ["", "Evidence (hourly, UTC), newest first:", "", "| hour | p50 | max | n |", "|---|---|---|---|", *t, ""] if t else [""]
        return "\n".join(lines + ev + [tail])
    while tbl and len(text(tbl)) >= BODY_MAX: tbl = tbl[:-1]           # cut the oldest rows first
    return text(tbl)

# ---------- the hourly run ----------
def run(d, ms, st, now, rows=None, prs=(), ctx=None, filer=None, dirs=None, acts=None, step_only=False):
    """One hourly pass (the gate is inside: once per clock hour). `ms` = the metrics state {id: {c, v, since}}; `st` = a dict kept by the caller;
    `acts` = the ids that have an A action (a red one goes through the ladder: no second issue); never raises for one metric: each is isolated. -> {drift: {id: cause}, steps: {id: suspect numbers}, filed: [ids]}."""
    rg = st.setdefault("regress", {})
    h0 = int(now - now % HOUR)
    if rg.get("hour") == h0: return {"skipped": "same hour"}
    rg["hour"] = h0
    if rows is None: rows = H.read_rows(Path(d) / "rollup.jsonl")
    if dirs is None: dirs = {i: s["dir"] for i, s in H.SPECS.items() if s["group"] in GROUPS}
    if acts is None:
        try: import health_act as HA; acts = set(HA.default_actions())
        except Exception: acts = set()
    ctx = {"now": now, "prs": list(prs), **(ctx or {})}
    out, filed_ts = {"drift": {}, "steps": {}, "filed": []}, rg.setdefault("filed", {})
    rg["issues"] = [t for t in rg.get("issues") or [] if now - t < DAY]
    def file(id, kind, m, cause=None, step=None, match=None):
        if id in NO_ISSUE: return
        if m.get("c") == "r" and id in acts: return             # the ladder acts on it
        if m.get("c") == "g": return                            # #4037, #1879: no filing or reopening for a drift or a step on a green metric
        if now - filed_ts.get(id, 0) < PER_METRIC_S or len(rg["issues"]) >= NEW_PER_DAY or filer is None: return
        express = m.get("c") == "r"
        lab = (H.SPECS.get(id) or {}).get("label", "")
        how, n = filer(id, f"Health regression: {id} {lab} ({kind})"[:100], _body(id, kind, m, cause, step, match, rows), express)
        if how == "wait": return                               # #4037: a closed issue inside its metric window: not filed, the next hour looks again
        filed_ts[id] = int(now); out["filed"].append(id)
        if how in ("created", "reopened"): rg["issues"].append(int(now))
    for id, direction in dirs.items():
        m = ms.get(id) or {}
        try:
            step = confirm_step(rg, id, step_change(rows, id, direction, now), now)
            if step:
                mt = match_prs(id, step["t"], ctx["prs"])
                out["steps"][id] = [p["number"] for p in mt["suspects"]]
                file(id, "step", m, step=step, match=mt, cause=drift_cause(id, {**ctx, "rows": rows, "dir": direction, "before": step["t"]}) if not mt["suspects"] else None)
            elif not step_only:
                dr = drift(rows, id, direction, now)
                if dr:
                    cause = drift_cause(id, {**ctx, "rows": rows, "dir": direction}); out["drift"][id] = cause
                    file(id, "drift", m, cause=cause)
        except Exception as e:
            out.setdefault("errors", {})[id] = repr(e)[:100]
    return out

if __name__ == "__main__":
    print(__doc__.splitlines()[0]); sys.exit(2)
