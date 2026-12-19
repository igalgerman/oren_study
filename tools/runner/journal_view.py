#!/usr/bin/env python3
"""#2760 (epic 2756, part 4/5) the Factory journal VIEW in the existing owner console (tab 'יומן').
A plain script, NO model, no gh, no new poll. The watchdog tick builds ONE small json from files the factory already keeps and pushes it through the SAME writer
as the other console cards (`console_state.post`, push key, table `console_state`, project `journal`): when something changed and at least every PUSH_EVERY_S.
So the cloud side adds no table and no read of its own; the page reads ONE row, only while its journal tab is open (D1 budget: tools/runner/d1_budget.json,
`journal_view_tick`: reads 0 rows, at most 12 row writes an hour: a change at most every MIN_GAP_S, no change every PUSH_EVERY_S;
the open page reads that one row every 30 s while the tab is open).

WHAT IS IN IT (every part says when it is unknown or stale; nothing is filled in backwards):
  events    the last 48 h (#3445) of the ONE journal (factory_journal.read, #2757-#2759), every kept event (incident_* and every warn / error / critical one, newest MAX_INCIDENT_EVENTS) plus the newest MAX_EVENTS routine (info) ones, cut to fit (routine first, #3004); store.routine_from = where the routine events start; #3724 repeated incident events of one incident are folded to the newest with its repeat count, and the newest MIN_PER_SOURCE events of every source (and the newest routine one) are cut last; a cut detail ends with an ellipsis; the page filters them (time, source, severity,
            worker, task, event). Fields are short: t time, s source, v severity, e event, w worker, k task, c correlation id, d detail line.
  store     ok | stale (the newest event is over 24 h old) | unknown (nothing was ever recorded: an empty store is NOT 'all quiet')
  workers / lanes / incidents_open   journal_events.workers_view / lanes_view / incidents_view (requested, cap and actual stay three values)
  forecast  the NEXT 24 HOURS, kept apart from the events: it is its own key, it is never written to the journal and nothing here reads it back as an event.
            It uses existing scheduler data ONLY: the order, blockers and ETA of the dashboard model (`plan` of console_now's saved model, the same eta_plan the tabs
            'עכשיו' / 'משימות' use), the nightly retro hour (config.toml), the lanes override and the freeze flag. Each ETA says where it comes from and when it was
            last updated (`source`, `updated_at`); an ETA the scheduler does not have is None with its reason (`why`), never a guess.
  items     #2782 cached title / state / labels / last-updated of the issues and PRs the events name (journal_items.py, copied once per tick from the existing gh_cache snapshot: no gh call).
            The page and the API answer from this; an entry older than 30 min is 'stale' (with its refresh time), one the cache never had is 'missing' (no title invented).
  day, week #3402 the `sample` events (one every 5 min, lane_count) in 15-min buckets over 24 h and hourly buckets over 7 days; a bucket = [most workers, allowed, can start,
            blocked, merges, problem flag, unknown flag, #3407 most waiting for you, why word of the last sample]; no sample in it = [null x6, 1] (no data, never filled in). Both arrays are never cut: the events give way (payload()).
  nd, pj   #3738 `nd` = {from, q}: one character per 15-min quarter of the whole 7 days ("-" sampled, 1 the PC was off (recorded gap), 2 the PC was up but the watchdog's sampler was silent, 0 unknown = before
            the journal has any event); no cap; `pj` = per project {day, week} buckets, ONE number each (workers + 100 x merged + 10000 x problem flag; None = no sample),
            from worker_up / worker_gone / pr_merged / warn+ events and the cached labels of the tasks (no new sample, no new store). Both are never cut (payload()).
#3736 THE DIARY: the small snapshot above stays for the home strip and the journal tab; EVERY event (not `sample`, not older than 14 days) also goes to the console's `events` table by `events_tick`:
new events only (a cursor on the append order, key `events` of journal_view.json), at most 200 a push, at most once a minute, none when nothing is new, `purge: true` once a day (the console keeps 14 days).
A detail with a private name, a secret or an email stays home; a question event goes without its detail. D1 budget: d1_budget.json `events`; tests: test_journal_events_push.py, tools/console/tests/diary.test.js.
Only counts, short ids and scrubbed titles; never play data (#786), never a prompt or a credential (the journal refuses them on write)."""
import hashlib, json, os, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import factory_journal as J
import pc_down as PD
import journal_events as JE
import journal_items as JI
import run_facts as RF      # #4086
import console_mirror as CM

PROJECT = "journal"
PUSH_EVERY_S = 600            # pushed when it changed, and at least this often (the page calls data older than 30 min 'old')
MIN_GAP_S = 300               # a CHANGE is pushed at most this often: at most 12 row writes an hour (a new event every minute must not mean a write every minute)
WINDOW_S = 86400              # the forecast horizon, and "stale" = the newest event is older than this
EVENTS_S = 172800             # #3445 the events pushed: the last 48 h (Roy reads them through the factory API; the console tab filters its list to 1 h / 6 h / 24 h)
KEPT_SEV = ("warn", "error", "critical")      # #3445 events of these severities (failures, refusals) are kept for the whole window (the newest MAX_WARN_EVENTS) next to the incident events; info events are cut first
MAX_BYTES = 26000             # the console API accepts this much for project `journal` (CON_JOURNAL_MAX in console_part.js); #3734: 2 KB more for the project on every event
ARRAYS_ROOM = 4000            # #3402 the sample arrays stay whole when this much room is left for the events beside them
MAX_EVENTS, MAX_INCIDENT_EVENTS, MAX_FORECAST = 120, 80, 12      # routine / incident events (#3004: incidents are kept first)
MAX_PC_OFF = 20               # #3564 the console API refuses more PC-off gaps than this (arr(o.pc_off,20) in console_part.js): only the newest are sent
MIN_PER_SOURCE = 5            # #3724 the cut keeps at least the newest this many events of EVERY source that has events in the window (one constant)
MAX_WARN_EVENTS, MAX_PUSHED = 40, 200      # #3445 the newest warn+ events that are not incidents (failures); the console takes at most 200 events
FORECAST_STALE_S = 1800
EVENTS_BATCH = 200            # #3736 the diary: at most this many events in one push (the console refuses more; d1_budget.json `events` says the same)
EVENTS_EVERY_S = 60           # a push of the NEW events at most once a minute (none when there is nothing new)
EVENTS_BACKFILL_S = 172800    # the first run sends the last 48 h only (14 days at once would eat the free write budget)
EVENTS_KEEP_DAYS = 14         # the console keeps this long; an older event is not sent, and the console drops it when it asks for the daily purge
PURGE_EVERY_S = 86400         # the daily job: `purge: true` in a push, once a day
QUESTION_EVENTS = ("owner_question", "owner_answer")      # their detail is never sent (no question text leaves the PC in a diary row)
SHOWN = ("running", "ready", "waiting", "blocked", "needs_you")      # the states of the scheduler's list that belong in a forecast
SOURCE = "dashboard eta_plan (measured merge rate), via the console model"

def _scrub(t):
    try:
        import scrub; return scrub.scrub(t)
    except Exception: return t
def _cut(t, n):
    """#2910 the first characters of t that take at most n UTF-16 units: the console counts like JavaScript (a character outside the BMP is 2 units), Python's [:n] counts code points."""
    out, used = [], 0
    for ch in str(t):
        u = 2 if ord(ch) > 0xFFFF else 1
        if used + u > n: break
        out.append(ch); used += u
    return "".join(out)
def _num(x): return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None

def _project_fn(runs):
    """#3734 -> f(task) = the project name of a task (the game project for a core / game labelled issue, else the registry's default); an event with no task, or a task the GitHub cache does not know,
    is the default project's. '' when there is no registry. Local files only (console_mirror.task_projects, the board's reader), never a GitHub call."""
    dflt, tm = CM.task_projects(runs)
    return lambda k: tm.get(k, dflt) if isinstance(k, int) and not isinstance(k, bool) else dflt

def _event(e, proj=None):
    d = e.get("detail") or {}
    # #2910 the console wants TEXT for s, e, c, w (the journal also accepts a bare number as a short id: sent as a number, the push got HTTP 400) and a whole number 0..1e12 or text for k
    o = {"t": e["ts"], "s": _cut(e.get("source", ""), 64), "v": e.get("severity", ""), "e": _cut(e.get("event", ""), 64), "c": _cut(e.get("correlation_id", ""), 64) or "-"}
    if e.get("worker") is not None: o["w"] = _cut(e["worker"], 64)
    pj = proj(e.get("task")) if proj else ""
    if pj: o["p"] = _cut(pj, 60)      # #3734 every event carries its project (none when there is no registry)
    k = e.get("task")
    if k is not None: o["k"] = k if isinstance(k, int) and not isinstance(k, bool) and 0 <= k <= 10**12 else _cut(k, 64)
    if e.get("event") == "run_usage":      # #4086 the four facts of a run in the console's one short line: harness, model, effort, usage (unknown = the word unknown)
        u = RF.usage_fields(d)
        t = _scrub(f"harness={_cut(d.get('harness') or 'unknown', 12)} model={_cut(d.get('model') or 'unknown', RF.MODEL_MAX)} effort={_cut(d.get('effort') or 'unknown', 12)} in={u['input']} out={u['output']} cache={u['cache_read']}")
        o["d"] = t if _units(t) <= 100 else _cut(t, 99) + "\u2026"
    elif d:
        items = sorted(d.items(), key=lambda kv: kv[0] != "reason")         # #3004 the reason first, so a cut takes the end of the line, not the reason
        t = _scrub(" ".join(f"{k}={v}" for k, v in items))
        if _is_incident(e) and "reason" in d and _units(t) > 100:           # #3082 the reason keeps its room: the other keys (kind, rule: the event name says the same) go first
            t = _scrub(f"reason={d['reason']}")
        o["d"] = t if _units(t) <= 100 else _cut(t, 99) + "\u2026"           # a cut line ends with the ellipsis: the reader sees it was cut
    return o

def _units(t): return sum(2 if ord(ch) > 0xFFFF else 1 for ch in str(t))
def _is_incident(e): return str(e.get("event", "")).startswith("incident_")
def _is_warn(e):
    """#3445 a warn / error / critical event that is not an incident (a failure, a refusal): kept apart from the routine info events."""
    return not _is_incident(e) and e.get("severity") in KEPT_SEV

def _fold_incidents(evs):
    """#3724 the `incident_repeated` events of one incident (correlation id) are folded to the NEWEST one, with the repeat count (the larger of the biggest `repeats` recorded and how many of them there are).
    The other incident events (open, owner, action, resolved) and every other event pass unchanged (#3004 all of them stay)."""
    last, n, out = {}, {}, []
    for e in evs:
        cid = e.get("correlation_id")
        if e.get("event") == "incident_repeated" and cid:
            r = (e.get("detail") or {}).get("repeats")
            n[cid] = max(n.get(cid, 0) + 1, r if isinstance(r, int) and not isinstance(r, bool) else 0)
            if cid not in last or e["ts"] >= last[cid]["ts"]: last[cid] = e
        else: out.append(e)
    for cid, e in last.items():
        e = dict(e); e["detail"] = {**(e.get("detail") or {}), "repeats": n[cid]}; out.append(e)
    return sorted(out, key=lambda e: e["ts"])

def _newest_per_source(evs, n, key="source"):
    """#3724 the newest n events of each source (a list of the events)."""
    by = {}
    for e in evs: by.setdefault(e.get(key, ""), []).append(e)
    return [e for g in by.values() for e in g[-n:]]

def _next_hour(now, hour):
    """epoch of the next local `hour`:00 after now (within 24 h)."""
    lt = time.localtime(now)
    t = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hour, 0, 0, 0, 0, -1))
    return int(t if t > now else t + WINDOW_S)

def _windows(now, w):
    out = []
    if "retro_hour" in w:
        h = w.get("retro_hour")
        if isinstance(h, int) and not isinstance(h, bool) and 0 < h < 24: out.append({"what": "retro", "state": "ok", "at": _next_hour(now, h)})
        elif h is None: out.append({"what": "retro", "state": "unknown", "at": None})      # 0 = the retro is off: no window
    ov = w.get("override")
    if isinstance(ov, dict) and ov.get("mode"):
        until = _num(ov.get("until"))              # runner.override_make stores a FLOAT (time.time() + 3 h); the console wants whole seconds
        until = int(until) if until is not None else None
        if until is None or until > now:
            n = ov["mode"] if ov["mode"] != "lanes" else f"lanes {ov.get('n')}"
            out.append({"what": "mode", "state": "ok", "name": _cut(n, 30), "until": until})
    if w.get("frozen") is True: out.append({"what": "frozen", "state": "ok"})
    return out

def _forecast(now, model, model_at, windows, proj=None):
    f = {"state": "unknown", "source": SOURCE, "updated_at": None, "items": [], "windows": _windows(now, windows or {})}
    if not isinstance(model, dict) or _num(model_at) is None: return f
    f["updated_at"] = int(model_at)
    f["state"] = "stale" if now - model_at > FORECAST_STALE_S else "ok"
    plan = model.get("plan") or {}
    rows = [r for r in (model.get("rows") or []) if isinstance(r, dict) and r.get("state") in SHOWN]
    for r in rows[:MAX_FORECAST]:
        v = plan.get(str(r["n"]), plan.get(r["n"]))
        it = {"n": r["n"], "t": _cut(_scrub(str(r.get("title") or "")), 80), "p": r.get("prio") or "-", "st": r["state"],
              "blockers": [b for b in (r.get("blockers") or []) if isinstance(b, int)][:5], "eta": None, "in24": False}
        if isinstance(v, (list, tuple)) and len(v) == 2 and all(_num(x) is not None for x in v):
            it["eta"] = {"lo": int(v[0]), "hi": int(v[1])}; it["in24"] = v[0] <= now + WINDOW_S
        else: it["why"] = _cut(v if isinstance(v, str) and v else "no estimate", 60)       # never an empty reason (the console refuses it)
        if proj and proj(r["n"]): it["j"] = _cut(proj(r["n"]), 60)      # #3734
        f["items"].append(it)
    f["more"] = max(0, len(rows) - MAX_FORECAST)
    return f

def _incident(every):
    """#2761 ONE historical incident for the shared API: the newest `incident_resolved` of the whole store (not only the last 24 h), with its open time, owner and how it ended.
    Only recorded facts; an open incident is not historical, and an empty or trimmed store says unknown. The open time comes from the recorded `incident_open` event, else from the
    recorded minutes open (never guessed)."""
    done = [e for e in every if e.get("event") == "incident_resolved"]
    if not done: return {"state": "unknown"}
    r = max(done, key=lambda e: e["ts"]); cid = r.get("correlation_id"); d = r.get("detail") or {}
    mine = [e for e in every if e.get("correlation_id") == cid]
    opened = next((e["ts"] for e in mine if e.get("event") == "incident_open"), None)
    owner = next(((e.get("detail") or {}).get("owner") for e in mine if e.get("event") == "incident_owner"), None)
    mins = d.get("open_min") if isinstance(d.get("open_min"), int) else None
    if opened is None and mins is not None: opened = r["ts"] - mins * 60
    if opened is None or mins is None or not isinstance(d.get("repeats"), int): return {"state": "unknown"}
    return {"state": "ok", "cid": _cut(cid, 64) or "unknown", "kind": _cut(d.get("kind") or "unknown", 40), "owner": _cut(owner or "unknown", 40), "source": _cut(r.get("source", ""), 64),
            "opened": int(opened), "resolved": int(r["ts"]), "resolution": _cut(_scrub(str(d.get("resolution") or "unknown")), 60) or "unknown", "open_min": mins, "repeats": d["repeats"]}

# ---------- #3738 why a stretch has no data, and the timeline of one project ----------
def _nodata(evs, gaps, now):
    """-> {"from": epoch of the first quarter, "q": one character per 15-min quarter of the last 7 days (672 characters, the whole week, never cut)}: "-" the quarter has a `sample`; otherwise why it has none:
    "1" the PC was off (a quarter at least half inside a recorded PC-off gap), "2" the PC was up (outside every recorded gap, the beat is tracked: pc_down records any gap over 10 min) but nothing sampled = the watchdog's
    sampler was silent, "0" unknown (before the journal has any event: nothing was tracked yet). Only recorded facts: nothing is filled in."""
    last = int(now // 900); first = last - 7 * 96 + 1
    sampled = {int(e["ts"] // 900) for e in evs if e.get("event") == "sample"}
    tracked = min((int(e["ts"] // 900) for e in evs), default=None)      # the oldest event of the week: before it nothing is known
    out = []
    for q in range(first, last + 1):
        if q in sampled: out.append("-"); continue
        a, b = q * 900, (q + 1) * 900
        off = sum(max(0, min(b, e) - max(a, s)) for s, e in gaps)
        out.append("1" if off >= 450 else "0" if tracked is None or q < tracked else "2")
    return {"from": first * 900, "q": "".join(out)}

def _per_project(evs, now, day, week, items, rules):
    """-> {project: {"day": [...], "week": [...]}}, a bucket = ONE whole number, workers + 100 x merged PRs + 10000 x problem flag (small: the arrays are never cut), of the tasks of that project, in the same buckets as `day` / `week`; a bucket with no sample is None (no data).
    From events the journal already holds: workers = worker_up / worker_gone (a worker already up before the 7 days is not counted), merges = pr_merged, problem = a warn+ event of one of its tasks.
    The project of a task comes from its cached labels (`_project_of`); a task the cache does not know is in no project."""
    names = list(rules[0] or {})
    cache = {}
    def proj(k):
        if k not in cache: cache[k] = _project_of(k, items.get(str(k)), rules) if isinstance(k, int) and not isinstance(k, bool) else None
        return cache[k]
    mine = {p: [] for p in names}
    for e in sorted(evs, key=lambda e: e["ts"]):
        if e.get("event") in ("worker_up", "worker_gone", "pr_merged") or e.get("severity") in KEPT_SEV:
            p = proj(e.get("task"))
            if p in mine: mine[p].append(e)
    out = {p: {} for p in names}
    for key, buckets, step in (("day", day, 900), ("week", week, 3600)):
        n = len(buckets); first = int(now // step) - n + 1
        for p in names:
            run, ptr, col = set(), 0, []
            for i in range(n):
                t0, t1 = (first + i) * step, (first + i + 1) * step
                peak, m, pb = len(run), 0, 0
                while ptr < len(mine[p]) and mine[p][ptr]["ts"] < t1:
                    e = mine[p][ptr]; ptr += 1; ev = e.get("event")
                    if ev == "worker_up": run.add(e["task"]); peak = max(peak, len(run))
                    elif ev == "worker_gone": run.discard(e["task"])
                    elif e["ts"] >= t0:
                        if ev == "pr_merged": m += 1
                        if e.get("severity") in KEPT_SEV: pb = 1
                b = buckets[i]
                col.append(None if b[6] == 1 and all(x is None for x in b[:6]) else min(peak, 99) + 100 * min(m, 99) + 10000 * pb)
            out[p][key] = col
    return out

def build(runs, now, model, model_at, windows):
    """-> the state dict pushed as project `journal`. Pure over the files at `runs` (the journal store, journal_state.json); never writes the journal."""
    newest = J.newest_ts(runs)                          # #2895: the store holds 90 days in rotated files; the console gets ONLY the last 24 h (one small page) and the newest event time
    if newest is None: st = {"state": "unknown", "newest_age_s": None}
    else:
        age = max(0, int(now - newest))
        st = {"state": "stale" if age > WINDOW_S else "ok", "newest_age_s": age}
    proj = _project_fn(runs)
    allev = _fold_incidents(J.read(since=now - EVENTS_S, runs=runs))              # #3724 the repeated events of one incident become ONE (the newest, with its repeat count) before the cut
    inc = [e for e in allev if _is_incident(e)][-MAX_INCIDENT_EVENTS:]          # #3004 every incident of the last 48 h first
    wrn = [e for e in allev if _is_warn(e)][-MAX_WARN_EVENTS:]                   # #3445 then the warn or worse events (failures), then the routine info events fill the rest
    rou = [e for e in allev if not _is_incident(e) and not _is_warn(e)][-MAX_EVENTS:]
    keep = {id(e): e for e in inc + wrn + rou + _newest_per_source(allev, MIN_PER_SOURCE)}      # #3724 every source keeps its newest events, whatever the others fill
    evs = sorted(keep.values(), key=lambda e: e["ts"])
    st["n"] = len(evs)
    kept_rou = [e for e in evs if not _is_incident(e) and not _is_warn(e)]      # #3724 the routine events really in the push (the per-source floor can add older ones than rou[0])
    st["routine_from"] = int(kept_rou[0]["ts"]) if kept_rou else None   # #2910 a WHOLE number: the journal stamps float seconds, the console refuses a fraction (rule top); routine events are shown from this time on (None: none)
    w = JE.workers_view(runs, now)
    lv = JE.lanes_view(runs, now)
    week_ev = J.read(since=now - 7 * 86400, runs=runs)                 # #3738 one read of the week: the reason of every no-data stretch and the per-project bands
    gaps = PD.load(runs); day = JE.buckets(runs, now, 86400, 900); week = JE.buckets(runs, now, 7 * 86400, 3600)
    lanes = {k: {"v": lv[k].get("value"), "state": lv[k].get("state", "unknown"), "age_s": lv[k].get("age_s")} for k in ("requested", "cap", "actual")}
    return {"v": 1, "at": int(now), "store": st, "events": [_event(e, proj) for e in evs],
            "workers": {"state": w["state"], "age_s": w["age_s"], "n": len(w["workers"])}, "lanes": lanes,
            "incidents_open": len(JE.incidents_view(runs, now)["open"]), "incident": _incident(J.read(runs=runs)), "forecast": _forecast(now, model, model_at, windows, proj),
            "items": JI.lookup(runs, now),
            "pc_off": [{"from": int(a), "to": int(b), "label": "PC off"} for a, b in [g for g in gaps if g[1] >= now - 7 * 86400][-MAX_PC_OFF:]],      # #3564 a PC-off gap is shown as PC off, not as empty samples
            "day": day, "week": week, "nd": _nodata(week_ev, gaps, now), "pj": _per_project(week_ev, now, day, week, JI.load(runs)["items"], _project_rules())}      # #2782 cached title / state / labels of the issues and PRs the events name: from the local cache, never from GitHub

def _size(s): return len(json.dumps(s, ensure_ascii=False).encode("utf-8"))

def payload(repo, state):
    """-> {"project", "repo", "state"}, cut to MAX_BYTES: the oldest ROUTINE events go first (down to 10), then the last forecast rows (down to 3), then the rest of the routine events,
    then the oldest warn+ events (failures, #3445), then the oldest incident events, then the rest of the forecast (#3004: incident events outlast routine ones), the 7 d and 24 h sample arrays (#3402) are never cut, they are left out only when the limit is under 4 KB above them. store.routine_from follows the cut. #3724 the newest MIN_PER_SOURCE events of every source are cut last, so every source stays in the push."""
    s = dict(state); s["events"] = list(s["events"]); fc = dict(s["forecast"]); fc["items"] = list(fc["items"]); s["forecast"] = fc
    s["store"] = dict(s["store"]); s["items"] = dict(s["items"]); s["items"]["list"] = list(s["items"]["list"])
    if _size({k: s.get(k) for k in ("day", "week", "nd", "pj")}) + ARRAYS_ROOM > MAX_BYTES: s["day"] = s["week"] = []; s.pop("nd", None); s["pj"] = {}      # #3402 only a limit far below the real one (24 KB) drops them (#3738: with the no-data reasons and the project bands)
    def tier(e): return 2 if e["e"].startswith("incident_") else 1 if e["v"] in KEPT_SEV else 0      # #3445 routine info, then warn+ (failures), then incidents
    protect = {id(e) for e in _newest_per_source(s["events"], MIN_PER_SOURCE, "s")}       # #3724 the newest events of every source are cut last
    newest_rou = next((e for e in reversed(s["events"]) if tier(e) == 0), None)      # #3724 the newest routine event is never cut: routine_from stays set while routine events exist
    def drop_oldest(t, hard=False):
        for i, e in enumerate(s["events"]):
            if tier(e) == t and e is not newest_rou and (hard or id(e) not in protect): s["events"].pop(i); return True
        return False
    def drop_any(): return any(drop_oldest(t) for t in (0, 1, 2)) or any(drop_oldest(t, True) for t in (0, 1, 2))      # unprotected routine, failure, incident; then the protected ones in the same order
    def routine_n(): return sum(1 for e in s["events"] if tier(e) == 0)
    while len(s["events"]) > MAX_PUSHED and drop_any(): pass
    while _size(s) > MAX_BYTES and s["items"]["list"]: s["items"]["list"].pop()          # #2782 cached item info goes first: the events are the journal
    while _size(s) > MAX_BYTES and (routine_n() > 10 or len(fc["items"]) > 3 or s["events"]):
        if routine_n() > 10 and drop_oldest(0): continue                                  # an unprotected routine event (none left: on to the forecast rows)
        if len(fc["items"]) > 3: fc["items"].pop(); fc["more"] = fc.get("more", 0) + 1; continue
        if not drop_any(): break      # routine first, then the oldest failure, the incidents last; the newest events of each source (#3724) only when nothing else is left
    r = [e["t"] for e in s["events"] if tier(e) == 0]
    if "routine_from" in s["store"]: s["store"]["routine_from"] = int(min(r)) if r else None
    while _size(s) > MAX_BYTES and (fc["items"] or fc["windows"]): (fc["items"] or fc["windows"]).pop()      # last resort: the push must never be refused for size (HTTP 413 every tick)
    return {"project": PROJECT, "repo": repo, "state": s}

def _digest(s):
    """What counts as a change: not the clock or the ages (they move every minute)."""
    d = json.loads(json.dumps(s)); d.pop("at", None); d["store"].pop("newest_age_s", None); d["workers"].pop("age_s", None)
    for v in d["lanes"].values(): v.pop("age_s", None)
    if isinstance(d.get("items"), dict):                       # #2782 a new refresh time alone is not a change (a changed title, state, label or fresh/stale is)
        d["items"].pop("at", None)
        for i in d["items"]["list"]: i.pop("r", None)
    return hashlib.sha1(json.dumps(d, sort_keys=True).encode()).hexdigest()

# ---------- the watchdog tick ----------
def _load(runs):
    try: return json.loads((Path(runs) / "journal_view.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
def _save(runs, st):
    try: Path(runs).mkdir(parents=True, exist_ok=True); (Path(runs) / "journal_view.json").write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass

def scheduler_data(runs, now):
    """-> (model, model_at, windows) from files that already exist: console_now's saved model, config.toml's retro hour, the override and freeze files."""
    runs = Path(runs); model = at = None
    try:
        st = json.loads((runs / "console_now.json").read_text(encoding="utf-8")); model, at = st.get("model"), st.get("built")
    except (OSError, ValueError): pass
    w = {}
    try:
        import runner as R; w["retro_hour"] = R.CFG.get("retro_hour")
    except Exception: pass
    try:
        ov = json.loads((runs / "override.json").read_text(encoding="utf-8")); w["override"] = ov if isinstance(ov, dict) else None
    except (OSError, ValueError): w["override"] = None
    w["frozen"] = (runs / "frozen").exists()
    return model, at, w

_UNSET = object()
def tick(now=None, c=None, http=None, runs=None, model=_UNSET, model_at=None, windows=None):
    """One watchdog pass (cheap: local files only): the snapshot row for the home strip and the journal tab, then (#3736) the new events for the diary. -> True when a push failed (the caller's backoff counts it). Never raises, never calls a model."""
    a = snapshot_tick(now, c, http, runs, model, model_at, windows)
    b = events_tick(now, c, http, runs)
    return a or b

def snapshot_tick(now=None, c=None, http=None, runs=None, model=_UNSET, model_at=None, windows=None):
    import console_mirror as CM, console_state as CS
    now = time.time() if now is None else now
    c = c or CM.conf()
    if not c: return False
    try:
        runs = Path(runs or J.runs_dir())
        if model is _UNSET: model, model_at, windows = scheduler_data(runs, now)
        try: JI.refresh(runs, now)                              # #2782 one local copy out of the existing gh_cache snapshot (no gh call)
        except Exception as e: CM.log(f"journal: items not refreshed: {type(e).__name__}: {e}")
        try:
            import scrub; scrub.require()                       # #876: no names list, nothing leaves
        except RuntimeError as e:
            CM.log(f"journal: {e}"); return True
        body = payload(_repo(), build(runs, now, model, model_at, windows or {}))
        dg, st = _digest(body["state"]), _load(runs)
        since = now - st.get("at", 0)
        if dg == st.get("digest") and since < PUSH_EVERY_S: return False
        if dg != st.get("digest") and since < MIN_GAP_S: return False                  # changed, but pushed less than 5 min ago: the next tick after the gap
        code, data = CS.post(c, body, http)
        if code != 200: CM.log(f"journal: not pushed (HTTP {code}{_why(data)}); retried next tick"); return True
        _save(runs, {**_load(runs), "digest": dg, "at": now, "bytes": _size(body["state"])})      # #3736 the events cursor lives in the same file: keep it
        return False
    except Exception as e:
        CM.log(f"journal: tick failed: {type(e).__name__}: {e}"); return True

# ---------- #3736 the diary: every NEW journal event, every minute, in batches ----------
def _project_rules():
    """-> ({name: {"kind", "labels"}}, default name) from the project registry (projects.toml); ({}, None) when it cannot be read."""
    try:
        import projects as P; reg = P.load()
        return ({n: {"kind": v.get("kind"), "labels": list(v.get("labels") or [])} for n, v in (reg.get("project") or {}).items()}, reg.get("default"))
    except Exception: return ({}, None)

def _project_of(task, item, rules):
    """The project of an event: its task's cached labels against the registry (a game project also owns the `core` lane label); an event with no task is a factory event (the default project);
    a task the cache does not know has NO project (never guessed)."""
    proj, dflt = rules
    if task is None: return dflt
    if not item: return None
    labels = set(item.get("labels") or [])
    for n, v in proj.items():
        if labels & (set(v.get("labels") or []) | ({"core"} if v.get("kind") == "game" else set())): return n
    return dflt

def _diary_row(e, items, rules):
    """One journal event -> the diary row the console stores ({id, t, s, v, e, c, w?, k?, ti?, p?, d?}), or None when it must not leave (a sample, too old, a private-looking detail)."""
    if e.get("event") == "sample" or not isinstance(e.get("id"), str): return None
    names = J.private_names()
    try:      # the RAW values, before the scrub rewrites a private name into a neutral word: an event that holds one stays home
        for v in list((e.get("detail") or {}).values()) + [e.get("worker"), e.get("correlation_id")]:
            if isinstance(v, str): J.check_text("diary", v, names)
    except J.Refused: return None
    o = _event(e)
    o["id"], o["t"] = e["id"], int(e["ts"])
    if not (isinstance(o.get("k"), int) and not isinstance(o["k"], bool)): o.pop("k", None)
    if e.get("event") in QUESTION_EVENTS: o.pop("d", None)
    item = items.get(str(o["k"])) if "k" in o else None
    if item and item.get("title"): o["ti"] = _cut(item["title"], 80)
    p = _project_of(o.get("k"), item, rules)
    if p: o["p"] = p
    return o

def events_batch(runs, now, es, items=None, rules=None):
    """-> (rows, new state) : the next up-to-EVENTS_BATCH events APPENDED since the cursor in `es` ({"ms", "ids"}), oldest first; es empty = the last 48 h."""
    items = items if items is not None else JI.load(runs)["items"]
    rules = rules or _project_rules()
    ms = es.get("ms") if isinstance(es.get("ms"), int) else int((now - EVENTS_BACKFILL_S) * 1000)
    done = set(es.get("ids") or []) if es.get("ms") == ms else set()
    fresh = [e for e in J.read(appended_after=ms, runs=runs) if e.get("id") not in done and e["ts"] >= now - EVENTS_KEEP_DAYS * 86400]
    fresh.sort(key=lambda e: (J.append_ms(e), e.get("id", "")))
    take = fresh[:EVENTS_BATCH]
    rows = [r for r in (_diary_row(e, items, rules) for e in take) if r]
    if not take: return [], {**es, "ms": ms, "ids": sorted(done)}
    last = J.append_ms(take[-1])
    ids = sorted({e["id"] for e in take if J.append_ms(e) == last} | (done if last == ms else set()))
    return rows, {**es, "ms": last, "ids": ids}

def events_tick(now=None, c=None, http=None, runs=None, items=None, projects=None):
    """The diary push: the NEW events since the cursor (journal_view.json, key `events`), at most EVENTS_BATCH, at most once a minute, none when there is nothing new; `purge: true` once a day.
    -> True when the push failed (the cursor stays, the same events go again). Never raises."""
    import console_mirror as CM
    now = time.time() if now is None else now
    c = c or CM.conf()
    if not c: return False
    try:
        runs = Path(runs or J.runs_dir()); st = _load(runs); es = dict(st.get("events") or {})
        if now - es.get("at", 0) < EVENTS_EVERY_S: return False
        try:
            import scrub; scrub.require()                       # #876: no names list, nothing leaves
        except RuntimeError as e:
            CM.log(f"journal events: {e}"); return True
        rows, nxt = events_batch(runs, now, es, items, projects)
        purge = now - es.get("purge_at", 0) >= PURGE_EVERY_S
        nxt["at"] = now
        if not rows and not purge:
            _save(runs, {**st, "events": nxt}); return False
        body = {"events": rows}
        if purge: body["purge"] = True
        code, data = (http or CM.http)("POST", c["url"].rstrip("/") + "/api/console/events", c["push_key"], body)
        if code != 200:
            CM.log(f"journal events: not pushed (HTTP {code}{_why(data)}); retried next tick"); return True
        if purge: nxt["purge_at"] = now
        if isinstance(data, dict) and data.get("skipped"): CM.log(f"journal events: the console skipped {data['skipped']} of {len(rows)}")
        _save(runs, {**st, "events": nxt}); return False
    except Exception as e:
        CM.log(f"journal events: tick failed: {type(e).__name__}: {e}"); return True

def _why(data):
    """#2910 the server's own reason for a refusal (its short `error` text only, never the payload or a key)."""
    e = data.get("error") if isinstance(data, dict) else None
    return f": {_cut(' '.join(e.split()), 80)}" if isinstance(e, str) and e.strip() else ""

def _repo():
    import ghcache; return ghcache.REPO

if __name__ == "__main__":
    s = build(J.runs_dir(), time.time(), *scheduler_data(J.runs_dir(), time.time()))
    print(json.dumps(payload("-", s)["state"], ensure_ascii=False))
