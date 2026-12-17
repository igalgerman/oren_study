#!/usr/bin/env python3
"""#4343 part 1C: the world map `.runs/world_map.json` (design section 4.2) and the nightly `HYGIENE:` line with the nine waste numbers W1..W9 (section 9.5). No model, no GitHub call.
- build(data, now): a PURE function of injected data -> the map (issues, runs, prs, merged_24h, problems, logs, scripts, creators, projects, flow, memory, numbers).
  Every input may be None / missing (unreadable): that part is empty and a number that needs it is None (printed "no data", never 0).
- load_inputs(now): reads the GitHub cache (ghcache.load) and local files only; write_map(): the thin atomic file writer.
- fingerprint(issue, ...): hash of body, labels, PR state, states of the issues it names, merged PRs touching its files. The map holds the HASH, never a body.
- numbers() / line(): the HYGIENE line; hygiene_line_now() writes `.runs/hygiene_history.json` at most once a day (value 7 days before).
- tick(): the watchdog hook, the map at most once an hour, never raises. stale_alarm(now, send): a map older than 26 h -> ONE `HYGIENE` alarm (inspector only), never raises.
Privacy (test_world_map.py): GitHub facts and run counts only. No play data, no kid's name (titles and log lines pass scrub.scrub), no owner chat text, no issue body or comment text.
Run: python3 tools/runner/world_map.py build | line | stale"""
import calendar, hashlib, json, os, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

MAP, HIST, FAIL = "world_map.json", "hygiene_history.json", "world_map_fail.json"
VERSION = 1
STALE_S, TICK_S = 26 * 3600, 3600
MACHINE = ("diagnosis", "followup", "retro", "deploy", "groom", "health", "main-red", "canary", "groomer")     # creators that are scripts, not people or role sessions
WINDOW_D, CLOSED_D = 7, 14
TARGETS = {f"W{n}": 0 for n in range(1, 10)}
WASTE_NAMES = {"W1": "started then closed, no merge", "W2": "machine issues closed with no change", "W3": "reopened more than once", "W4": "fix runs in round 3 or later",
               "W5": "first reviews failed on spec", "W6": "same PR head reviewed twice", "W7": "empty wake-ups", "W8": "diagnosis of finished work", "W9": "new minus closed"}
REF = re.compile(r"(?<![\w/])#(\d{1,6})\b")
FILE = re.compile(r"(?<![\w/.-])((?:[\w.-]+/)+[\w.-]+\.[A-Za-z]{1,5})\b")
LINK = re.compile(r"(?im)^\W*(part of|epic|split from|child of)\b:?\s*#(\d+)")
CHAT = re.compile(r"owner[ _-]?(chat|q\b|question|answer|said|says|message|reply)|\bchat\b", re.I)        # a log line about the owner's talk is never kept
ERRLINE = re.compile(r"error|exception|traceback|failed|failure|refused|timed? ?out", re.I)

def _runs(runs=None):
    if runs: return Path(runs)
    import runner as R
    return R.RUNS

def _ep(s):
    try: return calendar.timegm(time.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S")) if s else 0
    except ValueError: return 0

def _names(labels): return sorted({(l.get("name") if isinstance(l, dict) else l) for l in labels or [] if l})
def _scrub(t, n=160):
    try:
        import scrub; t = scrub.scrub(str(t or ""))
    except Exception: t = str(t or "")
    return t[:n]
def _day(now): return __import__("israel_time").day(now)   # Israel day (#951)
def _read_json(p):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError): return None

# ---------- pure helpers ----------
def refs(text, me=None): return sorted({int(n) for n in REF.findall(text or "")} - {me})
def files_named(text): return sorted(set(FILE.findall(text or "")))
def blockers(body):
    out = []
    for line in (body or "").splitlines():
        if line.lstrip(" \t-*>").lower().startswith("blocked by"): out += [int(x) for x in REF.findall(line)]
    return sorted(set(out))

def ci_colour(pr):
    st = ((pr.get("statusCheckRollup") or [{}])[-1] or {}).get("state") if pr.get("statusCheckRollup") else None
    return "green" if st == "SUCCESS" else "red" if st in ("FAILURE", "ERROR") else "pending" if st else "none"

def _pr_issue(pr):
    try:
        import stats; n = stats.pr_issue(pr)
    except Exception: n = 0
    return n or next((c.get("number") for c in pr.get("closingIssuesReferences") or [] if isinstance(c, dict)), 0) or 0

def all_prs(cache):
    """-> [(repo, pr)] of the infra and the game repo in the cache."""
    c = cache or {}
    return [("infra", p) for p in c.get("prs") or [] if isinstance(p, dict)] + [("game", p) for p in ((c.get("game") or {}).get("prs") or []) if isinstance(p, dict)]

def merged_prs(cache): return [(r, p) for r, p in all_prs(cache) if p.get("mergedAt") or p.get("state") == "MERGED"]

def fingerprint(issue, state_of, prs_of_issue, merged):
    """Hash of: the body, the sorted labels, the state of the issue's PRs, the state of every issue it names, and the merged PRs (merged after the issue was filed)
    that touched a file it names. Nothing else (comments, updatedAt, other issues, unrelated PRs) enters, so the same facts are never judged twice.
    state_of(n) -> 'open'|'closed'|'?'; prs_of_issue -> [(repo, pr)]; merged -> [(repo, pr)] merged PRs."""
    n, body = issue["number"], issue.get("body") or ""
    mine = files_named(body); made = _ep(issue.get("createdAt"))
    touch = sorted((r, p.get("number")) for r, p in merged if _ep(p.get("mergedAt")) >= made and mine and {f.get("path") for f in p.get("files") or [] if isinstance(f, dict)} & set(mine))
    parts = {"body": hashlib.sha256(body.encode("utf-8")).hexdigest(), "labels": _names(issue.get("labels")),
             "prs": sorted((r, p.get("number"), p.get("state"), bool(p.get("isDraft")), ci_colour(p)) for r, p in prs_of_issue),
             "named": [(m, state_of(m)) for m in refs(body, n)], "merged": touch}
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]

# ---------- parts ----------
def _events(data, now):
    ev = data.get("events")
    if ev is None: return None
    return [e for e in ev if isinstance(e, dict) and e.get("issue") is not None and e.get("ts", 0) >= now - CLOSED_D * 86400]

def _tok(e): return sum(e[k] for k in ("input", "output") if isinstance(e.get(k), int))

RUN_STATE = {"start": "running", "resolve": "running", "fix_done": "running", "retry": "running", "wait_resume": "running", "blocked": "blocked", "red_escalated": "blocked",
             "parked": "parked", "waiting": "waiting", "wait_save": "waiting", "merged": "done", "deployed": "done", "ended": "done"}

def runs_part(events, open_issues, state_of, now):
    out = {}
    for e in sorted(events or [], key=lambda e: e.get("ts", 0)):
        r = out.setdefault(e["issue"], {"starts": 0, "fix_rounds": 0, "fix_verdicts": 0, "tags": {}, "tokens": 0, "last_event": "", "last_ts": 0})
        ev = e.get("event")
        r["starts"] += ev == "start"; r["fix_rounds"] += ev == "fix_done"; r["tokens"] += _tok(e)
        if ev == "review_fix":
            r["fix_verdicts"] += 1
            for t in e.get("tags") or [e.get("sent") or "other"]: r["tags"][t] = r["tags"].get(t, 0) + 1
        r["last_event"], r["last_ts"] = ev, e.get("ts", 0)
    for r in out.values(): r["state"] = RUN_STATE.get(r["last_event"], "waiting")
    for i in open_issues:
        r = out.setdefault(i["number"], {"starts": 0, "fix_rounds": 0, "fix_verdicts": 0, "tags": {}, "tokens": 0, "last_event": "", "last_ts": 0, "state": ""})
        if not r["state"] or r["state"] == "done":
            labs = set(_names(i.get("labels"))); op = [b for b in blockers(i.get("body")) if state_of(b) == "open"]
            r["state"] = "blocked" if op else "ready" if "ready-for-agent" in labs and not {"blocked", "later", "manual", "in-progress"} & labs else "idle"
    return out

def logs_part(lines_by_name, n=10):
    """Top repeating error lines per log as counts, numbers/hex/quoted text masked, scrubbed; a line about the owner's chat is dropped."""
    out = {}
    for name, lines in (lines_by_name or {}).items():
        c = {}
        for l in lines or []:
            if not ERRLINE.search(l) or CHAT.search(l): continue
            s = re.sub(r"^[\[\s\d\-:,.TZ+/]+\]?\s*", "", l.strip())
            s = re.sub(r"'[^']*'|\"[^\"]*\"", "'…'", s); s = re.sub(r"0x[0-9a-f]+|\b[0-9a-f]{7,40}\b", "H", s); s = re.sub(r"\d+", "N", s)
            s = _scrub(s, 140)
            c[s] = c.get(s, 0) + 1
        out[name] = [{"line": k, "n": v} for k, v in sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[:n]]
    return out

def problems_part(data, now):
    al = data.get("alerts") or {}
    active = [{"rule": str(k).split("|")[0][:40], "subject": (re.sub(r"[^A-Za-z0-9#_.:\-]", "", str(k).partition("|")[2])[:30]), "n": v.get("n", 0), "last": v.get("last", 0)}
              for k, v in (al.get("items") or {}).items() if isinstance(v, dict) and v.get("last", 0) >= now - 86400]
    cache = data.get("cache") or {}; dep = ((cache.get("deploys") or {}).get(next(iter(cache.get("deploys") or {}), ""), []) or [])
    failed = bool(dep) and any((x or {}).get("state") in ("failure", "error", "FAILURE", "ERROR") for x in (dep[0].get("ctx") or {}).values())
    obs = {k: [_scrub(l, 160) for l in str(v or "").splitlines() if l.strip()][:3] for k, v in (data.get("observer") or {}).items()}
    return {"alarms_24h": sorted(active, key=lambda a: -a["last"])[:30], "alarm_counts": dict(al.get("counts") or {}),
            "main_red": (data.get("main_ci") or {}).get("state") in ("FAILURE", "ERROR"), "deploy_failed": failed, "observer": obs}

def scripts_part(data, now):
    acts = data.get("actions") or []; by = {}
    for a in acts:
        by.setdefault(str(a.get("source")), {}); k = str(a.get("kind")); by[str(a.get("source"))][k] = by[str(a.get("source"))].get(k, 0) + 1
    return {"actions_24h": len([a for a in acts if a.get("ts", 0) >= now - 86400]), "by_source": by, "files": data.get("state_ages") or {},
            "recent": [{"id": a.get("id"), "ts": a.get("ts"), "kind": a.get("kind"), "issue": a.get("issue"), "source": a.get("source"), "why": _scrub(a.get("why"), 120)} for a in acts[-40:]]}

def creators_part(open_i, closed_i, merged_issues, events, now):
    import creator
    op = {i["number"] for i in open_i}
    rows = [{"number": i["number"], "state": "open" if i["number"] in op else "closed", "created": _ep(i.get("createdAt")), "labels": _names(i.get("labels")), "not_planned": False} for i in open_i + closed_i]
    starts = {}
    for e in events or []:
        if e.get("event") == "start": starts[e["issue"]] = starts.get(e["issue"], 0) + 1
    sc = creator.score(rows, merged_issues, starts, now)
    hour = {}; day = {}
    for r in rows:
        for c in creator.of_labels(r["labels"]) or ["unknown"]:
            if r["created"] >= now - 86400: day[c] = day.get(c, 0) + 1
            if r["created"] >= now - 3600: hour[c] = hour.get(c, 0) + 1
    return {"score_7d": sc, "last_hour": hour, "last_24h": day}

def creator_of(i):
    try:
        import creator; return (creator.of_labels(i.get("labels")) or [creator.title_creator(i.get("title")) or "unknown"])[0]
    except Exception: return "unknown"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # once at import (tools/projects.py)
_REG = []
def project_of(files, labels):
    """-> (project, sub): the project of the first file the issue names (projects.toml), else by the core/pack labels."""
    try:
        import projects
        if not _REG: _REG.append(projects.load())
        for f in files:
            p, warn = projects.project_for_path(f, _REG[0], warn=lambda m: None)
            if not warn: return p, "/".join(f.split("/")[:2]) if f.count("/") > 1 else f.split("/")[0]
    except Exception: pass
    return ("game" if {"core", "pack"} & set(labels) else "infra"), ""

# ---------- the numbers ----------
def _coverage(cache, now, days=WINDOW_D):
    """Days of closed issues the cache really holds (it keeps ~300): None when under one day."""
    c = cache or {}; closed = c.get("closed") or []
    if not cache: return None
    w = float(days)
    if closed and (c.get("closed_total") or 0) > len(closed):
        oldest = min((_ep(x.get("closedAt")) for x in closed if x.get("closedAt")), default=0)
        w = min(w, (now - oldest) / 86400) if oldest else w
    return w if w >= 1 else None

def _r(x): return None if x is None else round(x, 1)

def numbers(data, now, issues=None):
    """-> {"window_days", "headline": {...}, "waste": {"W1": {"value", "target", "name"}, ...}}; a value that cannot be read is None."""
    cache, ev, rv = data.get("cache"), data.get("events"), data.get("reviews")
    w = _coverage(cache, now); cut = now - WINDOW_D * 86400
    opn = [i for i in (cache or {}).get("open") or [] if isinstance(i, dict)]; closed = [i for i in (cache or {}).get("closed") or [] if isinstance(i, dict)]
    ev = None if ev is None else [e for e in ev if isinstance(e, dict) and e.get("issue") is not None]
    merged_i = {e["issue"] for e in ev or [] if e.get("event") == "merged"}
    for _, p in merged_prs(cache): merged_i |= {c.get("number") for c in p.get("closingIssuesReferences") or [] if isinstance(c, dict)} | {_pr_issue(p)}
    merged_i -= {0, None}                                   # a merged PR with no linked issue is not issue 0
    closed_w = [i for i in closed if w and _ep(i.get("closedAt")) >= now - w * 86400]
    wv = {k: None for k in TARGETS}
    h = {k: None for k in ("open", "first_review_pass", "tokens_after_first_fix", "started_closed", "waiting_on_blocker", "blocked_over_2h", "fix2", "machine_per_day")}
    if cache: h["open"] = len(opn)
    first_start = {}
    for e in sorted(ev or [], key=lambda e: e.get("ts", 0)):
        if e.get("event") == "start": first_start.setdefault(e["issue"], e["ts"])
    if ev is not None and w:
        gone = [i for i in closed_w if i["number"] in first_start and i["number"] not in merged_i]
        wv["W1"] = _r(len(gone) / w); h["started_closed"] = wv["W1"]
    if cache and w:
        mac = lambda i: creator_of(i) in MACHINE
        wv["W2"] = _r(sum(1 for i in closed_w if mac(i) and i["number"] not in merged_i) / w)
        new = [i for i in opn + closed if _ep(i.get("createdAt")) >= now - w * 86400]
        wv["W9"] = _r((len(new) - len(closed_w)) / w)
        h["machine_per_day"] = _r(sum(1 for i in new if mac(i)) / w)
        diag = [i for i in new if creator_of(i) == "diagnosis"]
        wv["W8"] = _r(sum(1 for i in diag if (refs((i.get("title") or "") + " " + (i.get("body") or ""), i["number"]) or [0])[0] in merged_i) / w)
    if ev is not None:
        fx, first_fix, w4, w5, per, last = {}, {}, 0, 0, {}, {}
        for e in sorted(ev, key=lambda e: e.get("ts", 0)):
            n, t = e["issue"], e.get("ts", 0); last[n] = e
            if e.get("event") == "merged": fx[n] = 0
            if e.get("event") == "review_fix":
                fx[n] = fx.get(n, 0) + 1
                if t >= cut:
                    per[n] = per.get(n, 0) + 1
                    if fx[n] >= 3: w4 += 1
                    if n not in first_fix and "spec_miss" in (e.get("tags") or []): w5 += 1
                first_fix.setdefault(n, t)
        wv["W4"], wv["W5"] = _r(w4 / WINDOW_D), _r(w5 / WINDOW_D)
        h["fix2"] = sum(1 for v in per.values() if v >= 2)
        h["tokens_after_first_fix"] = int(sum(_tok(e) for e in ev if e.get("ts", 0) >= cut and e["issue"] in first_fix and e["ts"] > first_fix[e["issue"]]) / WINDOW_D)
        h["blocked_over_2h"] = sum(1 for i in opn if last.get(i["number"], {}).get("event") in ("blocked", "red_escalated") and now - last[i["number"]].get("ts", now) > 7200)
    if rv is not None:
        rows = [r for r in rv if isinstance(r, dict) and r.get("ts", 0) >= cut and r.get("kind") in ("review", "rereview") and not r.get("narrow") and not r.get("carried")]
        heads = {}
        for r in rows: heads[(r.get("pr"), r.get("head"))] = heads.get((r.get("pr"), r.get("head")), 0) + 1
        wv["W6"] = _r(sum(v - 1 for v in heads.values()) / WINDOW_D)
        firsts = {}
        for r in sorted([r for r in rv if isinstance(r, dict) and r.get("kind") == "review" and not r.get("narrow")], key=lambda r: r.get("ts", 0)): firsts.setdefault(r.get("pr"), r)
        fr = [r for r in firsts.values() if r.get("ts", 0) >= cut]
        if fr: h["first_review_pass"] = round(100 * sum(1 for r in fr if r.get("verdict") in ("pass", "notes")) / len(fr))
    if cache:
        state = {i["number"]: "open" for i in opn}; state.update({i["number"]: "closed" for i in closed})
        h["waiting_on_blocker"] = sum(1 for i in opn if any(state.get(b) == "open" for b in blockers(i.get("body"))))
    return {"window_days": _r(w), "headline": h, "waste": {k: {"value": wv[k], "target": TARGETS[k], "name": WASTE_NAMES[k]} for k in TARGETS}}

# ---------- the map ----------
def build(data, now):
    cache = data.get("cache") or {}
    opn = [i for i in cache.get("open") or [] if isinstance(i, dict)]
    clo = [i for i in cache.get("closed") or [] if isinstance(i, dict) and _ep(i.get("closedAt")) >= now - CLOSED_D * 86400]
    state = {i["number"]: "open" for i in opn}; state.update({i["number"]: "closed" for i in clo})
    state_of = lambda n: state.get(n, "?")
    events = _events(data, now); prs = all_prs(cache); merged = merged_prs(cache)
    by_issue = {}
    for r, p in prs:
        n = _pr_issue(p)
        if n: by_issue.setdefault(n, []).append((r, p))
    reviews = [r for r in data.get("reviews") or [] if isinstance(r, dict)]
    runs = runs_part(events, opn, state_of, now)
    merged_issues = {e["issue"] for e in events or [] if e.get("event") == "merged" and e.get("ts", 0) >= now - 7 * 86400} | {n for n, ps in by_issue.items() if any(p.get("mergedAt") for _, p in ps)}
    items, epics = [], {}; open_ids = {id(i) for i in opn}
    for i in opn + clo:
        n, body = i["number"], i.get("body") or ""; is_open = id(i) in open_ids
        fl, labs = files_named(body), _names(i.get("labels")); proj, sub = project_of(fl, labs)
        links = [{"kind": k.lower(), "issue": int(m)} for k, m in LINK.findall(body)]
        for l in links:
            if l["kind"] in ("part of", "epic", "child of"): epics.setdefault(l["issue"], []).append(n)
        e = {"number": n, "title": _scrub(i.get("title"), 120), "state": "open" if is_open else "closed", "labels": labs, "creator": creator_of(i), "project": proj, "sub": sub,
             "age_h": round((now - _ep(i.get("createdAt"))) / 3600, 1), "has_acceptance": "## Acceptance" in body, "files": fl[:20], "blocked_by": blockers(body),
             "named": refs(body, n)[:20], "links": links, "batch": refs(body, n)[:20] if str(i.get("title") or "").startswith("Batch:") else []}
        if is_open: e["fingerprint"] = fingerprint(i, state_of, by_issue.get(n, []), merged); e["open_blockers"] = [b for b in e["blocked_by"] if state_of(b) == "open"]
        items.append(e)
    rowsrv = {}
    for r in sorted(reviews, key=lambda r: r.get("ts", 0)):
        if r.get("kind") != "gate": rowsrv[r.get("pr")] = r      # #4324: a loop-gate row is no review verdict
    prs_out = {}
    for n, ps in by_issue.items():
        if n in state:
            prs_out[n] = [{"repo": r, "number": p.get("number"), "state": p.get("state"), "ci": ci_colour(p), "last_verdict": (rowsrv.get(p.get("number")) or {}).get("verdict", "") if r == "infra" else "",
                           "reviewed_head": ((rowsrv.get(p.get("number")) or {}).get("head") or "")[:12] if r == "infra" else "",
                           "head_reviewed": bool(r == "infra" and p.get("headRefOid") and (rowsrv.get(p.get("number")) or {}).get("head") == p.get("headRefOid"))} for r, p in ps]
    m24 = [{"repo": r, "number": p.get("number"), "title": _scrub(p.get("title"), 120), "files": [f.get("path") for f in p.get("files") or [] if isinstance(f, dict)][:30],
            "fixes": [c.get("number") for c in p.get("closingIssuesReferences") or [] if isinstance(c, dict)]} for r, p in merged if _ep(p.get("mergedAt")) >= now - 86400]
    projects = {}
    for e in items:
        k = e["project"] + ("/" + e["sub"] if e["sub"] else ""); p = projects.setdefault(k, {"open": 0, "ready": 0, "running": 0, "merged_7d": 0, "loop_cases": 0})
        if e["state"] == "open":
            p["open"] += 1; rs = runs.get(e["number"], {}); p["ready"] += rs.get("state") == "ready"; p["running"] += rs.get("state") == "running"; p["loop_cases"] += rs.get("fix_verdicts", 0) >= 3
        if e["number"] in merged_issues: p["merged_7d"] += 1
    ep = {n: {"open": sum(state_of(c) == "open" for c in cs), "closed": sum(state_of(c) == "closed" for c in cs)} for n, cs in epics.items()}
    lanes = int(data.get("lanes") or 3); queue = data.get("queue")
    flow = {"next_up": (queue or [])[:2 * lanes], "queue_known": queue is not None,
            "blocked_over_2h": sorted(n for n, r in runs.items() if r["state"] == "blocked" and state.get(n) == "open" and r["last_ts"] and now - r["last_ts"] > 7200),
            "two_fix_verdicts": sorted(n for n, r in runs.items() if r["fix_verdicts"] >= 2 and state.get(n) == "open")}
    mem = {}
    for a in data.get("actions") or []: mem.setdefault(str(a.get("issue")), []).append({"ts": a.get("ts"), "kind": a.get("kind"), "source": a.get("source"), "fp": a.get("fp", "")})
    return {"version": VERSION, "built": now, "cache_ts": cache.get("ts"), "issues": items, "runs": {str(k): v for k, v in runs.items() if state.get(k) == "open"},
            "prs": {str(k): v for k, v in prs_out.items()}, "merged_24h": m24, "problems": problems_part(data, now), "logs": logs_part(data.get("logs")),
            "scripts": scripts_part(data, now), "creators": creators_part(opn, clo, merged_issues, events, now) if cache else {}, "projects": {"by_project": projects, "epics": {str(k): v for k, v in ep.items()}},
            "flow": flow, "memory": {"per_issue": mem, "rejections": data.get("rejections") or []}, "numbers": numbers(data, now)}

# ---------- reading the real files, writing the map ----------
def _tail(p, n=2000):
    try:
        b = Path(p).read_bytes()[-400_000:].decode("utf-8", "replace"); return b.splitlines()[-n:]
    except OSError: return []

def _jsonl(p):
    try: return [d for d in (json.loads(l) for l in Path(p).read_text(encoding="utf-8").splitlines() if l.strip().startswith("{")) if isinstance(d, dict)]
    except (OSError, ValueError): return None

def load_inputs(now, runs=None):
    """Everything the builder needs, from local files; a part that cannot be read is None / empty. Never raises."""
    d = _runs(runs); data = {}
    def safe(k, f):
        try: data[k] = f()
        except Exception: data[k] = None
    import ghcache, stats
    safe("cache", ghcache.load)
    safe("events", lambda: stats.read_events(d / "stats.jsonl") if (d / "stats.jsonl").exists() else None)
    safe("reviews", lambda: _jsonl(d / "review_log.jsonl"))
    safe("alerts", lambda: _read_json(d / "alerts.json"))
    safe("main_ci", lambda: _read_json(d / "main_ci.json"))
    safe("observer", lambda: {n: (d / n).read_text(encoding="utf-8", errors="replace")[:1500] for n in ("observer.last", "ai_observer.last") if (d / n).exists()})
    safe("logs", lambda: {n: _tail(d / n) for n in ("runner.log", "watchdog.log")})
    def acts():
        import hygiene_log; return hygiene_log.read(now - 2 * 86400, d / hygiene_log.NAME)
    safe("actions", acts)
    safe("rejections", lambda: (_jsonl(d / "groom_rejections.jsonl") or [])[-50:])
    safe("state_ages", lambda: {p.name: int(now - p.stat().st_mtime) for p in sorted(list(d.glob("*.last")) + list(d.glob("*state.json")))[:40]})
    def queue():
        import runner as R
        iss = [{"number": i["number"], "labels": _names(i.get("labels")), "createdAt": i.get("createdAt") or "", "body": i.get("body") or ""} for i in (data.get("cache") or {}).get("open") or []]
        return R.queue_order(iss) if iss else None
    safe("queue", queue)
    return data

def write_map(m, runs=None):
    d = _runs(runs); d.mkdir(parents=True, exist_ok=True); p = d / MAP; tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    for i in range(5):
        try: os.replace(tmp, p); return p
        except PermissionError:
            if i == 4: raise
            time.sleep(0.2)
    return p

def build_now(now=None, runs=None, write=True):
    now = time.time() if now is None else now
    m = build(load_inputs(now, runs), now)
    if write: write_map(m, runs)
    return m

# ---------- the HYGIENE line ----------
def _fmt(v, unit=""):
    if v is None: return "no data"
    return (f"{int(v)}" if float(v) == int(v) else f"{v:.1f}") + unit

def _tokfmt(v): return "no data" if v is None else (f"{v / 1e6:.1f}M" if v >= 1e6 else f"{v / 1e3:.0f}k" if v >= 1e3 else str(v)) + "/day"

def not_falling(value, before, target=0):
    """A number that is not lower than 7 days before and is not at its target (0; W9: at or below 0) is marked."""
    if value is None or before is None or value <= target: return False
    return value >= before

def line(nums, before=None, cap_note=""):
    """Pure -> the one `HYGIENE:` line. before = {W1: value 7 days ago or None}."""
    h, w, before = nums["headline"], nums["waste"], before or {}
    head = [f"open {_fmt(h['open'])}", "first-review pass " + _fmt(h["first_review_pass"], "%"), "tokens after first fix " + _tokfmt(h["tokens_after_first_fix"]),
            "started-then-closed-no-merge " + _fmt(h["started_closed"], "/day"), "waiting on blocker " + _fmt(h["waiting_on_blocker"]), "blocked over 2h " + _fmt(h["blocked_over_2h"]),
            "2+ fix verdicts " + _fmt(h["fix2"]), "machine-filed " + _fmt(h["machine_per_day"], "/day")]
    waste = []
    for k in sorted(w):
        v = w[k]["value"]; b = before.get(k)
        waste.append(f"{k} {_fmt(v)} (7d ago {_fmt(b)}, target {'<=0' if k == 'W9' else w[k]['target']})" + (" NOT FALLING" if not_falling(v, b, w[k]["target"]) else ""))
    return "HYGIENE: " + "; ".join(head) + " | " + "; ".join(waste) + (f" | {cap_note}" if cap_note else "")

def cap_note():
    """In log mode: what the intake cap would have done (intake_cap.would_have(), built elsewhere; absent = no note)."""
    try:
        import hygiene_flags
        if not hygiene_flags.log_only("intake-cap"): return ""
        import intake_cap
        fn = getattr(intake_cap, "would_have", None)
        if not fn: return ""
        r = fn()
        if isinstance(r, dict) and "listed" in r: r = f"{r.get('listed', 0)} findings listed, {r.get('later', 0)} filed as later in {r.get('window_h', 24)} h"
        return "intake cap (log mode) would have: " + str(r)[:160]
    except Exception: return ""

def _gate_note(now, runs):
    """#4344: the skeptic (calls, tokens, pass and flag counts, flags on owner tasks) and the start gate, appended to the HYGIENE line; '' when neither ever ran."""
    try:
        import hygiene_hooks; out = hygiene_hooks.note(now, runs)
    except Exception: out = ""
    try:
        import groom; out += groom.note(now, runs)          # #4345: the groomer's runs, actions, questions, closes stop and ladder
    except Exception: pass
    return out

def load_history(runs=None):
    d = _read_json(_runs(runs) / HIST)
    return d if isinstance(d, dict) else {}

def before_values(hist, now):
    """The values of the newest day that is 7 to 10 days old (None when there is none)."""
    for back in range(7, 11):
        e = (hist.get("days") or {}).get(_day(now - back * 86400))
        if isinstance(e, dict): return e
    return None

def record_history(nums, now, runs=None):
    """Once a day at most: today's waste numbers -> .runs/hygiene_history.json (20 days kept). -> True when written."""
    try:
        d = _runs(runs); hist = load_history(runs); days = hist.setdefault("days", {}); k = _day(now)
        if k in days: return False
        days[k] = {n: v["value"] for n, v in nums["waste"].items()}
        for old in sorted(days)[:-20]: days.pop(old)
        d.mkdir(parents=True, exist_ok=True); p = d / HIST; tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(hist), encoding="utf-8"); os.replace(tmp, p); return True
    except Exception: return False

def hygiene_line_now(now=None, runs=None, data=None, record=True):
    """The nightly line from the real files; records today's numbers once. Never raises -> 'HYGIENE: unavailable (...)'."""
    try:
        now = time.time() if now is None else now
        nums = numbers(load_inputs(now, runs) if data is None else data, now)
        before = before_values(load_history(runs), now)
        text = line(nums, before, cap_note()) + _gate_note(now, runs)
        if record: record_history(nums, now, runs)
        return text
    except Exception as e: return f"HYGIENE: unavailable ({e!r})"

# ---------- freshness: the watchdog hook and the alarm ----------
def map_age(now, runs=None):
    m = _read_json(_runs(runs) / MAP)
    return None if not isinstance(m, dict) or not m.get("built") else now - m["built"]

def stale_alarm(now=None, send=None, runs=None):
    """A map older than 26 h (or never built for 26 h while builds fail) -> ONE message through send(text) (the watchdog's HYGIENE alarm, inspector only). Never raises. -> the text or None."""
    try:
        now = time.time() if now is None else now; age = map_age(now, runs)
        if age is None:
            f = _read_json(_runs(runs) / FAIL); age = now - f["first"] if isinstance(f, dict) and f.get("first") else None
        if age is None or age < STALE_S: return None
        text = (f"HYGIENE: the world map is {int(age // 3600)} h old (limit 26 h). Owner: inspector. "
                "Action: run `python3 tools/runner/world_map.py build`, read the 'world map' lines of watchdog.log for the error, fix it, and check .runs/world_map.json is new.")
        if send: send(text)
        return text
    except Exception: return None

def tick(now, runs=None, send=None, data=None, log=None):
    """Watchdog hook: build the map at most once an hour (a failed build is retried after an hour too), then the stale check. Never raises. Skipped under OREN_TEST unless data is given."""
    if data is None and os.environ.get("OREN_TEST"): return None
    out = None
    try:
        d = _runs(runs); age = map_age(now, runs); fail = _read_json(d / FAIL) or {}
        if (age is None or age >= TICK_S) and now - fail.get("last", 0) >= TICK_S:
            try:
                m = build(load_inputs(now, runs) if data is None else data, now); write_map(m, runs); out = m
                try: (d / FAIL).unlink()
                except OSError: pass
            except Exception as e:
                (d / FAIL).write_text(json.dumps({"first": fail.get("first") or now, "last": now}), encoding="utf-8")
                if log: log(f"world map build failed: {e!r}")
    except Exception as e:
        if log:
            try: log(f"world map tick failed: {e!r}")
            except Exception: pass
    stale_alarm(now, send, runs)
    return out

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    if a == ["build"]: m = build_now(); print(f"world map written: {len(m['issues'])} issues, {len(m['merged_24h'])} merged in 24 h")
    elif a == ["line"]: print(hygiene_line_now(record=False))
    elif a == ["stale"]: print(stale_alarm() or "fresh")
    else: print(__doc__); sys.exit(2)


def summary_waste(now=None, runs=None, data=None):
    """The waste numbers of the daily owner summary: {"started": W1, "closed_no_change": W2, "third_round": W4}, a number that cannot be read is left out (the line then says so). Never raises."""
    try:
        now = time.time() if now is None else now
        w = numbers(load_inputs(now, runs) if data is None else data, now)["waste"]
        return {k: w[c]["value"] for k, c in (("started", "W1"), ("closed_no_change", "W2"), ("third_round", "W4")) if w.get(c, {}).get("value") is not None}
    except Exception: return {}
