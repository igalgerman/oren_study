"""#3954: the data of the redesigned panel, from the local files only (no network, no model, no invented value): the workers now (why more or fewer than suggested),
the needs-you groups (do now / later), who handles a failing health row, and today hour by hour (the factory journal's 5-minute worker samples and its events).
board.py puts it in board.json `redesign`; board.js draws it. A value nothing records stays None / '' and the view says so."""
import json, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "runner"))
import no_lane as NL      # #5068: the one place that names the labels `manual` and `hand`

SAMPLE_S = 300                 # one journal sample every 5 minutes (#3402)
SPAN_JOIN_S = 450              # two short samples this close are one stretch
GAP_MIN = 10                   # this much of an hour with no reading = "not measured" for the hour
EXPRESS, OWNER = ("express", "P0", "fast-path"), (*sorted(NL.NO_LANE), "owner-worker", "owner-now")      # the owner's own running work: hand / manual and the owner-worker labels
ITEMS_MAX = 8
WHY_HE = {"poller": "קריאת GitHub לא התעדכנה", "none ready": "לא הייתה משימה מוכנה", "paused": "הפעלות בענן מושהות", "ci gate": "שער הבדיקות הוריד נתיבים",
          "day limit": "מגבלת היום נוצלה"}   # #4104: "governor" is the fallback when no blocker matched, not a cause: no entry = no recorded reason
WHY_SHORT = {"poller": "GitHub לא נקרא", "none ready": "אין משימה מוכנה", "paused": "הענן מושהה", "ci gate": "הבדיקות נכשלות", "day limit": "מגבלת היום"}

def _midnight(now): t = time.localtime(now); return time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1))
def _hhmm(t): return time.strftime("%H:%M", time.localtime(t))
def _int(x): return x if isinstance(x, int) and not isinstance(x, bool) else None
def _names(i): return {x["name"] if isinstance(x, dict) else x for x in (i or {}).get("labels") or []}
def _raw(runs, name):
    try: d = json.loads((Path(runs) / name).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}
def _scrub(t):
    try:
        import scrub
        return scrub.scrub(t)
    except Exception: return t
def _clean(t, n=80):
    """One line for the panel: links and long hashes out, the question's options out, cut at a word."""
    t = re.sub(r"https?://\S+", "", str(t or "")).split("\n")[0]
    t = re.split(r"\s+(?:1[.)]|א\))\s+", t)[0]
    t = " ".join(t.split())
    return t if len(t) <= n else t[:n - 1].rsplit(" ", 1)[0] + "…"

def _events(runs, since, now):
    try:
        import factory_journal as J
        return J.read(since=since, until=now, runs=Path(runs))
    except Exception: return None

# ---------- the needs-you list: to-do steps are "do now"; a step that waits for something else is not in owner_todo's list at all (it is `owner_later`, board.py) ----------
def steps(todos, gh, repo_url, now):
    """todos = the open to-do steps (owner_todo's snapshot; issue / repo / steps when it has them). -> {do: [...]}; None = unknown.
    waits = the open issues blocked by the step's issue."""
    if not isinstance(todos, list): return None
    op = {i["number"]: i for i in (gh or {}).get("open") or [] if isinstance(i, dict) and isinstance(i.get("number"), int)}
    blockers = lambda body: [int(n) for line in str(body or "").splitlines() if line.lstrip(" \t-*>").lower().startswith("blocked by") for n in re.findall(r"#(\d+)", line)]
    do = []
    for t in todos:
        if not isinstance(t, dict): continue
        n = _int(t.get("issue"))
        url = f"https://github.com/{t['repo']}/issues/{n}" if n and t.get("repo") else ""
        cmd = next((s.split(":", 1)[1].strip() for s in t.get("steps") or [] if str(s).startswith("להריץ:")), "")
        here = not t.get("repo") or not repo_url or str(repo_url).rstrip("/").lower().endswith("/" + str(t["repo"]).lower())      # a step of another repo: its number is not one of this repo's issues (review note)
        waiting = sorted(k for k, i in op.items() if n and here and n in blockers(i.get("body")))
        at = t.get("at") if isinstance(t.get("at"), (int, float)) else None
        o = {"tap": t.get("auto") is False, "title": _clean(t.get("title") or "צעד פתוח", 120), "at": at, "url": url, "cmd": cmd[:160], "n": n,
             "waits": f"{_clean(op[waiting[0]].get('title'), 60)} · #{waiting[0]}" + (f", ועוד {len(waiting) - 1}" if len(waiting) > 1 else "") if waiting else ""}
        do.append(o)
    key = lambda o: (not o["waits"], o["at"] or now)
    return {"do": sorted(do, key=key)}

# ---------- today, hour by hour ----------
def _hour(t): return time.localtime(t).tm_hour

def _floor_hour(t):
    x = time.localtime(t); return time.mktime((x.tm_year, x.tm_mon, x.tm_mday, x.tm_hour, 0, 0, 0, 0, -1))

def samples_by_hour(events, first):
    """{hour index from `first` (an hour start): that hour's samples}."""
    out = {}
    for e in events:
        if e.get("event") == "sample" and e["ts"] >= first:
            d = e.get("detail") or {}
            out.setdefault(int((e["ts"] - first) // 3600), []).append({"ts": e["ts"], "w": _int(d.get("workers")), "a": _int(d.get("allowed")), "r": _int(d.get("can_start")), "why": str(d.get("why") or ""), "ex": _int(d.get("express")), "ow": _int(d.get("owner"))})
    return out

def short(s):
    """A sample in which workers were missing: fewer ran than allowed while something could start."""
    return s["w"] is not None and s["a"] is not None and s["w"] < s["a"] and (s["r"] or 0) > 0

def hour_workers(samples, start, end):
    """One hour from its samples, by minutes (5 per sample). -> {run, high, sug, below_min = short_min, run_min, gap_min, spans, why, short_from/to (first stretch), gap_from/to}.
    short_min = minutes with fewer workers than allowed while work could start; run_min = the other measured minutes in which a worker ran; gap_min = minutes with no count.
    spans = only the short stretches (never first-to-last short sample); why = the most common real blocker among the short samples ('' = no recorded reason)."""
    known = [s for s in samples if s["w"] is not None]
    miss = [s for s in known if short(s)]
    sug = max((s["a"] for s in known if s["a"] is not None), default=None)
    high = max((s["w"] for s in known), default=None)
    run = min((s["w"] for s in miss), default=None) if miss else high
    covered = min(end - start, len(known) * SAMPLE_S)
    reasons = [WHY_HE[s["why"]] for s in miss + [s for s in samples if s["w"] is None] if s["why"] in WHY_HE]
    why = max(sorted(set(reasons)), key=reasons.count) if reasons else ""
    seen = {int((s["ts"] - start) // SAMPLE_S) for s in known}
    holes = [start + i * SAMPLE_S for i in range(int((end - start) // SAMPLE_S)) if i not in seen]
    def spans(ts):   # runs of samples at most SPAN_JOIN_S apart (real samples come every 250-340 s) -> [[from, to]]
        out = []
        for t in sorted(ts):
            if out and t - out[-1][2] <= SPAN_JOIN_S: out[-1][1], out[-1][2] = t + SAMPLE_S, t
            else: out.append([t, t + SAMPLE_S, t])
        return [[_hhmm(a), _hhmm(min(end, b))] for a, b, _ in out]
    sp, gp = spans([s["ts"] for s in miss]), spans(holes)
    ran = sum(1 for s in known if s["w"] > 0 and not short(s))
    over = [s for s in known if s["a"] is not None and s["w"] > s["a"]]      # #4104: more ran than allowed (never also short)
    peak = lambda key, ss: max((s[key] for s in ss if s.get(key) is not None), default=None)
    cap = lambda n: min(n * SAMPLE_S // 60, 60)
    (sf, st), (gf, gt) = sp[0] if sp else ("", ""), (gp[0][0], gp[-1][1]) if gp else ("", "")
    return {"run": run, "high": high, "sug": sug, "below_min": cap(len(miss)), "short_min": cap(len(miss)), "run_min": cap(ran), "gap_min": max(0, int((end - start - covered) // 60)), "why": why, "spans": sp,
            "over_min": cap(len(over)), "over_n": max((s["w"] - s["a"] for s in over), default=0), "over_express": peak("ex", over), "over_owner": peak("ow", over),
            "short_from": sf, "short_to": st, "gap_from": gf, "gap_to": gt, "still": bool(miss) and known[-1] is miss[-1]}

def _pl(n, one, many): return one if n == 1 else f"{n} {many}"

def day(events, gh, texts, todo_rows, now, open_keys=frozenset()):
    """The last 24 hours, hour by hour. -> {hours: newest first, summary (today only), below: {minutes, hours} (today)} or None (no journal). `texts` = {question key: its text} (owner_q's local record)."""
    if events is None: return None
    midnight, first = _midnight(now), _floor_hour(now) - 23 * 3600
    titles = {i["number"]: str(i.get("title") or "") for k in ("closed", "open") for i in (gh or {}).get(k) or [] if isinstance(i, dict) and isinstance(i.get("number"), int)}
    prs = {p.get("number"): p for p in (gh or {}).get("prs") or [] if isinstance(p, dict)}
    repo = next((str(p.get("url") or "").rsplit("/pull/", 1)[0] for p in prs.values() if p.get("url")), "")
    by_hour = {}
    def add(t, ev):
        if t >= first: by_hour.setdefault(int((t - first) // 3600), []).append({**ev, "at": _hhmm(t), "ts": t})
    seen = set()
    for e in events:
        d, t, ev = e.get("detail") or {}, e["ts"], e.get("event")
        if ev == "pr_merged":
            n, pr = _int(e.get("task")), _int(d.get("pr"))
            if (n or pr) in seen: continue
            seen.add(n or pr)
            title = titles.get(n) or str((prs.get(pr) or {}).get("title") or "")
            num = n or pr
            add(t, {"t": "done", "title": _clean(title, 70) or "שם לא שמור", "n": num, "url": f"{repo}/{'issues' if n else 'pull'}/{num}" if repo and num else ""})
        elif ev == "owner_answer" and d.get("key") or ev == "owner_question" and d.get("key") in open_keys:   # "waiting for you" = still open
            add(t, {"t": "ans" if ev == "owner_answer" else "wait", "title": _clean(_scrub(texts.get(d["key"]) or ""), 90) or "שאלה שהטקסט שלה לא שמור"})
    for r in todo_rows:
        if r.get("at") and r["at"] <= now: add(r["at"], {"t": "wait", "title": "צעד שלך: " + r["title"], "url": r.get("url", ""), "waits": r.get("waits", "")})
    # game updates that went live: a merged PR that changed the game, at the first successful deploy after it
    deploys = sorted(t for t in _deploy_times(gh) if t >= first)
    for p in prs.values():
        at = _iso(p.get("mergedAt"))
        if at is None or at < first: continue
        game = any(str(f.get("path") or "").startswith("oren2/") and "/tests/" not in f["path"] for f in p.get("files") or [] if isinstance(f, dict))   # game-tree-ok: a path prefix from the PR file list; no file is read
        live = next((d for d in deploys if d >= at), None) if game else None
        if live: add(live, {"t": "live", "title": _clean(p.get("title"), 80), "url": str(p.get("url") or "")})
    samples = samples_by_hour(events, first)
    hours, below_min, below_hours = [], 0, 0
    counts = dict.fromkeys(("done", "live", "prob", "prob_open", "ans", "wait"), 0)
    for i in range(24):
        h0 = first + i * 3600
        w = hour_workers(samples.get(i, []), h0, min(h0 + 3600, now))
        evs = sorted(by_hour.get(i, []), key=lambda x: x["ts"])
        probs, is_now = [], i == 23
        if w["below_min"]:
            k = max(1, (w["sug"] or 0) - (w["run"] or 0))
            probs.append({"t": "prob", "title": f"{_pl(k, 'חסר עובד אחד', 'עובדים חסרו')}, {w['below_min']} דקות", "why": w["why"] or "אין סיבה רשומה",
                          "from": w["short_from"], "to": w["short_to"], "spans": w["spans"], "open": is_now and w["still"], "missing": k})
            if h0 >= midnight: below_min += w["below_min"]; below_hours += 1
        if w["gap_min"] >= GAP_MIN:
            probs.append({"t": "gap", "title": f"לא נמדד, {w['gap_min']} דקות", "why": w["why"] or "אין דגימות ביומן: המחשב ישן או כבוי, או שהדוגם לא רץ",
                          "from": w["gap_from"], "to": w["gap_to"], "open": is_now and w["run"] is None, "missing": 0})
        if h0 >= midnight:
            for e in probs + evs:
                k = "prob" if e["t"] == "gap" else e["t"]
                counts[k] += 1
                if e.get("open"): counts["prob_open"] += 1
        hours.append({"h": _hour(h0), "ts": h0, "yday": h0 < midnight, "now": is_now, "run": w["run"], "high": w["high"], "sug": w["sug"], "below": w["below_min"] > 0,
                      "gap": w["gap_min"] >= GAP_MIN, "short_min": w["short_min"], "run_min": w["run_min"], "over_min": w["over_min"], "over_n": w["over_n"], "over_express": w["over_express"], "over_owner": w["over_owner"], "gap_min": w["gap_min"], "events": probs + evs})
    return {"hours": hours[::-1], "below": {"minutes": below_min, "hours": below_hours}, "summary": counts}

def _iso(s):
    try:
        import calendar
        return calendar.timegm(time.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError: return None

def _deploy_times(gh):
    for commits in ((gh or {}).get("deploys") or {}).values():
        for c in commits or []:
            x = ((c or {}).get("ctx") or {}).get("deploy") or {}
            if str(x.get("state") or "").upper() == "SUCCESS" and _iso(x.get("at")) is not None: yield _iso(x["at"])

# ---------- the workers now ----------
def workers(events, b, rule_he, now):
    """-> {running, allowed, over, under, why_over, why_suggested, missing_since} from the board's own counts (None = unknown)."""
    c, gh_running = b.get("counts") or {}, b.get("running") or []
    w, a, cs = c.get("working"), c.get("allowed"), c.get("can_start")
    out = {"running": w, "allowed": a, "under": 0, "over": 0, "why_over": "", "why_suggested": "", "missing_since": "", "short": ""}
    if a is not None:
        out["why_suggested"] = (f"למה {a} מומלצים? {rule_he}." if a != 1 else f"למה מומלץ אחד? {rule_he}.") + (f" {cs} משימות מוכנות להתחיל." if cs is not None else "")
    if w is None or a is None: return out
    out["under"], out["over"] = max(0, a - w) if cs != 0 else 0, max(0, w - a)
    if out["over"]:
        labs = [set(r.get("labels") or []) for r in gh_running]
        # #4104: only express work can be the cause (capped at the excess); the owner's own tasks run outside the count: said "in addition"
        ex, ow = min(out["over"], sum(1 for l in labs if l & set(EXPRESS))), sum(1 for l in labs if (l & set(OWNER)) and not l & set(EXPRESS))
        extra = ex
        out["over_express"], out["over_owner"] = ex, ow
        more = f" בנוסף {_pl(ow, 'עבודה אחת שלך', 'עבודות שלך')}, מחוץ לספירה." if ow else ""
        out["why_over"] = (f"{_pl(out['over'], 'עובד אחד', 'עובדים')} מעל המומלץ: {_pl(ex, 'עבודה דחופה אחת', 'עבודות דחופות')}. {'היא לא נספרת' if ex == 1 else 'הן לא נספרות'} בתקרה.{more}" if ex
                           else f"הסיבה לא רשומה: כנראה התקרה ירדה אחרי שהם התחילו, וריצה לא נעצרת באמצע.{more}")
        out["short"] = "עבודה דחופה" if extra else "תקרה ירדה?"   # the few words the workers tile says
    if out["under"]:
        last = next((str((e.get("detail") or {}).get("why") or "") for e in reversed(events or []) if e.get("event") == "sample"), "")
        out["short"], out["reason"] = WHY_SHORT.get(last, "אין סיבה רשומה"), WHY_HE.get(last, "")
    elif not out["over"] and a == 0: out["short"] = "מומלץ: אפס"
    if out["under"] and events:
        since = None
        for e in (e for e in events if e.get("event") == "sample"):
            d = e.get("detail") or {}
            s = {"w": _int(d.get("workers")), "a": _int(d.get("allowed")), "r": _int(d.get("can_start"))}
            since = (since or e["ts"]) if short(s) else None
        if since: out["missing_since"] = _hhmm(since)
    return out

# ---------- health: who handles a row that is not fine ----------
WHO_HE = {"orchestrator": "המנהל", "executor": "המבצע", "inspector": "המפקח", "watchdog": "השומר", "owner": "אתה"}

def health_who(b, runs, now):
    """-> {row key: {who, expected}} for the rows that are not ok. who = the fix issue named by the row, else the open incident's handler, else nobody (said so)."""
    out = {}
    inc = (_raw(runs, "journal_state.json").get("incidents") or {})
    keys = {"main_tests": ("MAIN-RED", "CI-RED"), "deploy": ("DEPLOY",), "game_site": ("SITE", "LIVE", "GAME"), "usage": ("USAGE",), "this_pc": ("PC", "WATCHDOG")}
    for r in b.get("health") or []:
        if not isinstance(r, dict) or r.get("state") == "ok": continue
        m = re.search(r"משימת תיקון #(\d+) \(([^)]*)\)", str(r.get("text") or ""))
        who = f"משימה #{m[1]}, {m[2]}" if m else ""
        if not who:
            who = next((str(v.get("owner") or "") for k, v in sorted(inc.items()) if isinstance(v, dict) and any(p in k.upper() for p in keys.get(r.get("key"), ()))), "")
        out[r.get("key")] = {"who": WHO_HE.get(who, who) or "אין מטפל רשום", "expected": "לא ידוע"}
    return out

def build(runs, b, gh, now, rule, todos=None):
    """b = the board built so far. todos = an override of the to-do snapshot (the preview passes the console rows with issue and steps). Each part fails alone."""
    events = _events(runs, min(_midnight(now), _floor_hour(now) - 23 * 3600), now)
    if todos is None:
        m = _raw(runs, "inspector_mod.json")
        todos = (m.get("data") or m).get("todos") if now - (m.get("at") or 0) <= 1200 else None
    def part(fn):
        try: return fn()
        except Exception as e: print(f"board_day: {e!r}", file=sys.stderr); return None
    held = (lambda r: {k for k, v in r.items() if isinstance(v, dict)} if isinstance(r, dict) else set())((_raw(runs, "owner_waiting.json") or {}).get("rows"))      # a row that is not an object is no wait (same rule as board.waiting_of)     # #3954: a waiting step is listed once, in the Later box (`owner_later`)
    if isinstance(todos, list): todos = [t for t in todos if not (isinstance(t, dict) and t.get("key") in held)]
    st = part(lambda: steps(todos, gh, b.get("repo_url"), now))
    texts = {k: str((v or {}).get("text") or "") for k, v in (_raw(runs, "owner_q.json").get("texts") or {}).items() if isinstance(v, dict)}
    open_keys = {q.get("key") for q in b.get("owner_qs") or [] if isinstance(q, dict) and q.get("key")}
    def site():   # the live game page (config health_site_url): the live detail links to it
        import runner
        return str(runner.CFG.get("health_site_url") or "")
    return {"workers": part(lambda: workers(events, b, rule, now)), "steps": st, "site": part(site) or "",
            "day": part(lambda: day(events, gh, texts, st["do"] if st else [], now, open_keys)),
            "health_who": part(lambda: health_who(b, runs, now)) or {}}
