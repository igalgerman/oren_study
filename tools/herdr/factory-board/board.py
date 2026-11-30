"""factory board writer (#1119, #1233): reads the runner's LOCAL files in .runs/ and writes ONE small board.json for the herdr-app view (main.js).
No network, no gh, no writes anywhere but board.json. A missing or stale source becomes None (= 'unknown' on the board),
never a green or red guess. The watchdog calls write() every minute (board_tick); the CLI is only for a one-off run.
Usage: python3 board.py [RUNS_DIR] [OUT_FILE]   (default RUNS = ../../runner/.runs, OUT = RUNS/board.json)"""
import calendar, json, os, re, sys, time
from datetime import datetime
from pathlib import Path

STALE_S = 600            # a source older than 10 min is unknown
MOVING_RED_S = 1200      # last merge older than 20 min while PRs are ready -> red
RUNNER_CAN_MERGE = ("review", "ci", "merging")   # a PR in any other state (draft, blocked, ci-red, conflict, owner) is not ready for the runner

def _src(runs, name, now, key="ts"):
    """-> data when fresh, else None. Freshness = the file's own timestamp field `key` (epoch s); most usage.json / governor.json
    files carry no epoch field, so then the file's modified time is used (that is intended)."""
    p = Path(runs) / name
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(d, dict): return None
        at = d.get(key)
        if not isinstance(at, (int, float)): at = p.stat().st_mtime
        return d if now - at <= STALE_S else None
    except Exception: return None

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")   # fixed English words: strftime("%a") follows the PC's locale

def _hhmm(t): return time.strftime("%H:%M", time.localtime(t))

def _reset_text(iso, with_day):
    """usage.json reset (ISO string, may be None or junk) -> local 'HH:MM' / 'Ddd HH:MM', else None. The mod never does time-zone math."""
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
        if with_day: return f"{DAYS[time.localtime(t).tm_wday]} {_hhmm(t)}"
        return _hhmm(t)
    except Exception: return None

def _lanes(runs, now):
    """#1233: lanes.py writes lanes.json only while the poller runs and deletes it on exit. Missing file = nothing runs here = {"issues": []} (a real 0).
    Fresh = its issues. Present but stale (> STALE_S) or not valid JSON = None (unknown)."""
    p = Path(runs) / "lanes.json"
    try: raw = p.read_text(encoding="utf-8")
    except FileNotFoundError: return {"issues": []}
    except Exception: return None
    try:
        d = json.loads(raw)
        if not isinstance(d, dict): return None
        at = d.get("at")
        if not isinstance(at, (int, float)): at = p.stat().st_mtime
        if now - at > STALE_S: return None
        return {"issues": [int(i) for i in d.get("issues") or []]}
    except Exception: return None

def _ci_state(d):
    """#1327: main_ci.json `state` as ghcache.main_ci_of writes it: SUCCESS -> pass, FAILURE / ERROR -> fail; PENDING, "", anything else -> None."""
    st = (d or {}).get("state")
    return "pass" if st == "SUCCESS" else "fail" if st in ("FAILURE", "ERROR") else None

def _plabel(issue):
    for l in issue.get("labels") or []:
        n = l.get("name") if isinstance(l, dict) else l
        if isinstance(n, str) and re.fullmatch(r"P[0-3]", n): return n
    return None

def _queue(runs, gh, now):
    q = _src(runs, "queue.json", now, "at")
    if q is None or not isinstance(q.get("order"), list): return None
    order = [n for n in q["order"] if isinstance(n, int)]
    by = {i.get("number"): i for i in (gh or {}).get("open") or []}
    nxt = [{"n": n, "title": str(by.get(n, {}).get("title") or ""), "p": _plabel(by.get(n, {}))} for n in order[:4]]
    return {"ready": len(order), "next": nxt, "open": len(gh["open"]) if gh and gh.get("open_complete") else None}

def _questions(insp):
    qs = (insp or {}).get("qs")
    if not isinstance(qs, list): return None
    s = lambda q, k: q[k] if isinstance(q.get(k), str) else ""
    out = [{"text": q["text"], "en": s(q, "en"), "window": s(q, "window"), "url": s(q, "url")}   # #1233: en = the English original (owner_q.open_questions)
           for q in qs if isinstance(q, dict) and isinstance(q.get("text"), str)]
    return out[:5]

def _alarms(runs, now):
    a = _src(runs, "usage_alarms.json", now, "at")
    if a is None or not isinstance(a.get("active"), list): return None
    sent = a.get("sent") if isinstance(a.get("sent"), dict) else {}
    return [{"name": str(n), "since": _hhmm(sent[n]) if isinstance(sent.get(n), (int, float)) else None} for n in a["active"]]

def _midnight(now, back=0):
    t = time.localtime(now)
    return time.mktime((t.tm_year, t.tm_mon, t.tm_mday - back, 0, 0, 0, 0, 0, -1))

def _today(runs, gh_times, now):
    """#1233: {merged, started, blocked, tests_failed}, each [today, yesterday] by LOCAL calendar day. merged comes from the gh cache (None when it is
    stale), the rest from stats.jsonl events (None when the file is missing)."""
    t0, y0 = _midnight(now), _midnight(now, 1)
    pair = lambda ts: [sum(1 for t in ts if t0 <= t <= now), sum(1 for t in ts if y0 <= t < t0)]
    ev = None
    try:
        ev = []
        for line in (Path(runs) / "stats.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(line)
                if isinstance(e, dict) and isinstance(e.get("ts"), (int, float)): ev.append(e)
            except ValueError: pass
    except Exception: ev = None
    of = lambda name: None if ev is None else pair([e["ts"] for e in ev if e.get("event") == name])
    out = {"merged": None if gh_times is None else pair(gh_times), "started": of("start"), "blocked": of("blocked"), "tests_failed": of("test_fail")}
    return out if any(v is not None for v in out.values()) else None

def _projects(gh):
    """#1233: one row per project the data gives. Row 1 = the registry's default project (open issues + open PRs from the gh cache); then the
    kind='game' project, only when the cache has a `game` section (issues None: they live in the default backlog). No source for a third repo: no row."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        import projects as P
        reg = P.load(os.environ.get("PROJECTS_TOML") or None); allp = P.projects(reg)   # read the env at call time (tests point it at a dummy registry)
    except Exception: return None
    d = reg.get("default")
    if d not in allp: return None
    rows = [{"name": d, "kind": allp[d].get("kind", ""), "issues": len(gh["open"]) if gh is not None and isinstance(gh.get("open"), list) else None,
             "prs": gh.get("open_prs") if gh is not None else None}]
    for name, pr in allp.items():
        if pr.get("kind") == "game" and name != d and (gh is None or gh.get("game")):
            rows.append({"name": name, "kind": "game", "issues": None, "prs": (gh["game"].get("open_prs") if gh is not None else None)})
    return rows

def _epoch(iso):
    try: return calendar.timegm(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S"))
    except Exception: return None

def pr_why(p):
    """One word for why an open PR waits."""
    labels = {(l.get("name") if isinstance(l, dict) else l) for l in p.get("labels") or []}
    ci = ((p.get("statusCheckRollup") or [{}])[0] or {}).get("state")
    if p.get("isDraft"): return "draft"
    if "blocked" in labels: return "blocked"
    if p.get("mergeable") == "CONFLICTING": return "conflict"
    if ci in ("FAILURE", "ERROR"): return "ci-red"
    if labels & {"owner-merge", "no-automerge"}: return "owner"
    if ci in ("PENDING", "EXPECTED"): return "ci"
    if p.get("autoMergeRequest"): return "merging"
    return "review"

def build(runs, now=None):
    now = time.time() if now is None else now
    gh = _src(runs, "gh_cache.json", now)
    prs = merged = merged_ts = None
    if gh is not None:
        allp = gh.get("prs") or []
        prs = [{"n": p.get("number"), "why": pr_why(p), "title": str(p.get("title") or "")} for p in allp if str(p.get("state", "")).upper() == "OPEN"]
        ts = sorted(t for t in (_epoch(p.get("mergedAt")) for p in allp) if t)
        merged_ts = ts
        merged = {"last_age_s": int(now - ts[-1]) if ts else None,
                  "last24": sum(1 for t in ts if now - 86400 <= t <= now), "prev24": sum(1 for t in ts if now - 172800 <= t < now - 86400)}
    usage = _src(runs, "usage.json", now, "at")
    insp = _src(runs, "inspector_mod.json", now, "at")
    ci = _src(runs, "main_ci.json", now, "at")
    rate = (gh or {}).get("rate") or {}
    g = rate.get("graphql")
    gh_pct = round(100 * g[0] / g[1]) if isinstance(g, list) and len(g) == 2 and g[1] else None
    moving = None
    if merged is not None:
        age, waiting = merged["last_age_s"], sum(p["why"] in RUNNER_CAN_MERGE for p in prs or [])
        moving = "red" if waiting and (age is None or age > MOVING_RED_S) else "ok"
    u = None
    if usage is not None:
        bk = {b.get("kind"): b for b in usage.get("buckets") or [] if isinstance(b, dict)}   # #706 shape (buckets) or the old flat fields
        five, week = bk.get("five_hour") or {}, bk.get("seven_day") or {}
        u = {"five_h": five.get("pct", usage.get("five_h_pct")), "week": week.get("pct", usage.get("week_pct")),
             "five_h_reset": _reset_text(five.get("reset", usage.get("five_h_reset")), False), "week_reset": _reset_text(week.get("reset", usage.get("week_reset")), True)}
    oq = (insp.get("data") or insp).get("owner_q") if insp is not None else None
    return {"at": int(now), "at_local": _hhmm(now),
            "lanes": _lanes(runs, now),
            "prs": prs, "merged": merged, "moving": moving,
            "queue": _queue(runs, gh, now),
            "owner_q": oq if isinstance(oq, int) else None,
            "owner_qs": _questions(insp.get("data") or insp) if insp is not None else None,
            "alarms": _alarms(runs, now),
            "gh_pct": gh_pct,
            "main_ci": None if ci is None else _ci_state(ci),
            "usage": u,
            "projects": _projects(gh),
            "today": _today(runs, merged_ts, now)}

def write(runs, out, now=None):
    out = Path(out); tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(build(runs, now), ensure_ascii=False), encoding="utf-8"); os.replace(tmp, out)

def main(argv):
    runs = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[2] / "runner" / ".runs"
    out = Path(argv[2]) if len(argv) > 2 else runs / "board.json"
    write(runs, out)

if __name__ == "__main__": main(sys.argv)
