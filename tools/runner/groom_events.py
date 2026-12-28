"""#4345 part 3C (design section 7, as changed by D3): the event triggers. A free script (zero tokens) in the groomer's watchdog step. D3: a trigger only QUEUES its
tasks for that night's run (groom_state.json "queue"); the model never decides when to wake and never polls. Edge-triggered: a trigger fires on a change, once, then waits
out its cooldown. The ONE free first action left is the creator pause (stop the line: its new issues are filed but not ready, at most 6 h by the clock).
| trigger                     | fires when                                                           | cooldown            |
| flags                       | one skeptic-flagged issue waiting 10 min, or 4 flagged                | 30 min              |
| burst                       | 15 or more new issues in 30 min                                      | 60 min              |
| spam                        | one creator files 5+ in 60 min, or 3 near-same titles in 10 min      | once per creator per 6 h (+ the pause) |
| alarm                       | the same alarm rule opens 3 times in 6 h, or an issue reopens a 2nd time | once per rule per 24 h |
| red                         | a second red-main streak in 24 h                                     | once per check per 24 h |
| blocked                     | a task blocked over 2 h, not waiting for the owner                   | once per task       |
| fix2                        | a task gets its 2nd fix verdict                                      | once per task       |
| needs-update                | the worker said NEEDS-UPDATE                                         | once per task       |
| cap                         | machine-made issues reach 30 in 24 h, or all new pass 130            | once per 24 h; scope = the top 3 creators' issues |
One switch for all of them: the `groom` flag (off = no trigger fires). Ignored on purpose: a timer repeat with no change of state, anything inside its cooldown, usage and pace alarms, a first red main, a failed deploy, top priority filings,
"PR is idle" alarms, alarms about the groomer itself, a task at the run cap. At 80 percent of the daily token ceiling only the stuck (blocked, fix2) and spam triggers queue.
Each tick drops queued numbers that are not open issues (#5228).
An open, judgeable task raises ONE alarm after 26 h from queueing or the last intentional waiting tick, whichever is later. State `.runs/groom_events.json`."""
import difflib, json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import groom as G

STATE = "groom_events.json"
TRIGGERS = ("flags", "burst", "spam", "alarm", "red", "blocked", "fix2", "needs-update", "cap")
COOLDOWN = {"flags": 1800, "burst": 3600, "spam": 6 * 3600, "alarm": 86400, "red": 86400, "cap": 86400}      # blocked, fix2, needs-update: once per task
ONCE = ("blocked", "fix2", "needs-update")
STUCK_OR_SPAM = ("blocked", "fix2", "spam")
PAUSE_S = 6 * 3600
QUEUE_ALARM_S = 26 * 3600
IGNORE_RULES = re.compile(r"usage|pace|governor|budget|idle|pr[- ]?idle|deploy|groom|HYGIENE", re.I)
NEVER_PAUSED = ("owner",)

def _p(runs): return Path(runs) / STATE
def load(runs): return G._read(_p(runs), {})
def save(runs, st): G._write(_p(runs), st)
def on(trigger): return G.mode() != "off"      # #4520: one switch (`groom`) for every trigger

def _sim(a, b): return difflib.SequenceMatcher(None, G._norm(a), G._norm(b)).ratio()

def detect(sig, now):
    """Pure: the signals -> {trigger: [(key, [issues])]} of the conditions that are TRUE now (cooldowns and edges are applied in scan)."""
    out = {t: [] for t in TRIGGERS}
    fl = [f for f in sig.get("flags") or []]
    if fl and (len(fl) >= 4 or any(now - f["ts"] >= 600 for f in fl)): out["flags"].append(("flags", [f["issue"] for f in fl]))
    new = [x for x in sig.get("new") or [] if now - x["ts"] <= 3600]
    b30 = [x for x in new if now - x["ts"] <= 1800]
    if len(b30) >= 15: out["burst"].append(("burst", [x["issue"] for x in b30]))
    by = {}
    for x in new: by.setdefault(x.get("creator") or "untagged", []).append(x)
    for cr, xs in by.items():
        if cr in NEVER_PAUSED: continue
        ten = [x for x in xs if now - x["ts"] <= 600]
        near = any(sum(1 for y in ten if _sim(x.get("title"), y.get("title")) >= 0.85) >= 3 for x in ten)
        if len(xs) >= 5 or near: out["spam"].append((cr, [x["issue"] for x in xs]))
    al = {}
    for a in sig.get("alarms") or []:
        if now - a["ts"] <= 6 * 3600 and not IGNORE_RULES.search(a["rule"]): al.setdefault(a["rule"], []).append(a)
    for rule, xs in al.items():
        if len(xs) >= 3: out["alarm"].append((f"rule:{rule}", sorted({x["issue"] for x in xs if x.get("issue")})))
    for r in sig.get("reopens") or []:
        if r.get("count", 0) >= 2: out["alarm"].append((f"reopen:{r['issue']}", [r["issue"]]))
    streaks = [s for s in sig.get("red") or [] if now - s["ts"] <= 86400]
    by_check = {}
    for s in streaks: by_check.setdefault(s.get("check") or "main", []).append(s)
    for ck, xs in by_check.items():
        if len(xs) >= 2: out["red"].append((f"check:{ck}", sorted({x["issue"] for x in xs if x.get("issue")})))      # a first red main is ignored (its own script owns it)
    for b in sig.get("blocked") or []:
        if now - b["since"] > 7200 and not b.get("owner_wait") and not b.get("run_cap"): out["blocked"].append((f"task:{b['issue']}", [b["issue"]]))
    for f in sig.get("fix2") or []:
        if not f.get("run_cap"): out["fix2"].append((f"task:{f['issue']}", [f["issue"]]))
    for u in sig.get("needs_update") or []: out["needs-update"].append((f"task:{u['issue']}", [u["issue"]]))
    cap = sig.get("cap") or {}
    if (cap.get("machine") or 0) >= 30 or (cap.get("all") or 0) > 130: out["cap"].append(("cap", list(cap.get("top_issues") or [])))
    return out

def scan(sig, st, now, ceiling_frac=0.0):
    """Pure. -> (queued {issue: why}, fired [(trigger, key)], pauses {creator: until}, st). Edge: a key that was true at the last scan does not fire again until it was
    false once AND its cooldown passed; a once-per-task key never fires twice."""
    st = json.loads(json.dumps(st or {})); last = st.setdefault("last", {}); true_prev = set(st.get("true") or []); true_now = set()
    queued, fired, pauses = {}, [], dict(st.get("pauses") or {})
    for trig, hits in detect(sig, now).items():
        for key, issues in hits:
            k = f"{trig}|{key}"; true_now.add(k)
            if not on(trig): continue
            if ceiling_frac >= 0.8 and trig not in STUCK_OR_SPAM: continue
            if trig in ONCE and k in last: continue
            if k in true_prev and trig not in ONCE: continue                                      # still true since last scan: no new edge (a timer repeat)
            if trig in COOLDOWN and now - last.get(k, 0) < COOLDOWN[trig]: continue
            last[k] = now; fired.append((trig, key))
            for n in issues: queued.setdefault(n, trig)
            if trig == "spam": pauses[key] = now + PAUSE_S
    st["true"] = sorted(true_now); st["pauses"] = {c: u for c, u in pauses.items() if u > now}
    st["last"] = {k: v for k, v in last.items() if now - v < 8 * 86400 or k.split("|")[0] in ONCE}
    return queued, fired, st["pauses"], st

def creator_paused(creator, now=None, runs=None, labels=()):
    """file.py asks this: True = file the issue but not ready (stop the line, 6 h at most by the clock). Owner orders and top priority are never paused."""
    try:
        if creator in NEVER_PAUSED or "P0" in (labels or ()) or "owner-order" in (labels or ()) or G.mode() != "on": return False
        now = time.time() if now is None else now
        return (load(runs or G._runs()).get("pauses") or {}).get(creator, 0) > now
    except Exception: return False

# ---------- the real signals (cache, skeptic log, alerts, main red, world map, needs-update) ----------
def signals(now, runs, cache, st):
    import world_map as WM
    runs = Path(runs); gst = G._read(runs / G.STATE, {}); judged = gst.get("judged") or {}
    opn = [i for i in (cache or {}).get("open") or [] if isinstance(i, dict)]
    labs = {i["number"]: set(G.names(i.get("labels"))) for i in opn}
    cap = lambda n: bool(labs.get(n, set()) & {"run-cap", "parked"})
    sig = {}
    try:
        import skeptic
        sig["flags"] = [{"issue": d["issue"], "ts": d["ts"]} for d in skeptic.read_log(runs, now - 86400) if d.get("result") == "FLAG" and d.get("issue") in labs and str(d["issue"]) not in judged]
    except Exception: pass
    sig["new"] = [{"issue": i["number"], "ts": WM._ep(i.get("createdAt")), "title": i.get("title") or "", "creator": next((l[8:] for l in labs[i["number"]] if l.startswith("creator:")), "untagged")}
                  for i in opn if now - WM._ep(i.get("createdAt")) <= 3600 and not labs[i["number"]] & {"P0"}]
    # alarm openings: the per-rule raise counts of alerts.json, diffed tick to tick (an opening is a count that grew)
    try:
        counts = (G._read(runs / "alerts.json", {}).get("counts") or {}); prev = st.get("alarm_counts") or {}
        opens = [x for x in st.get("alarm_opens") or [] if now - x["ts"] <= 6 * 3600]
        if prev:
            for r, c in counts.items():
                for _ in range(max(0, int(c) - int(prev.get(r, 0)))): opens.append({"rule": r, "ts": now})
        st["alarm_counts"] = counts; st["alarm_opens"] = opens[-200:]; sig["alarms"] = opens
    except Exception: pass
    # reopens: an issue closed at the last look and open now
    closed_prev = set(st.get("closed_seen") or [])
    ro = st.setdefault("reopens", {})
    for i in opn:
        if i["number"] in closed_prev: ro[str(i["number"])] = ro.get(str(i["number"]), 0) + 1
    st["closed_seen"] = sorted(i["number"] for i in (cache or {}).get("closed") or [] if isinstance(i, dict))[-3000:]
    sig["reopens"] = [{"issue": int(k), "count": v} for k, v in ro.items() if int(k) in labs]
    # red main streaks: each new `since` of main_red.json is a streak start
    try:
        mr = G._read(runs / "main_red.json", {}); s = mr.get("since")
        reds = [x for x in st.get("red_starts") or [] if now - x["ts"] <= 86400]
        if s and not any(x.get("since") == s for x in reds): reds.append({"ts": now, "since": s, "check": str(mr.get("check") or "main"), "issue": mr.get("issue")})
        st["red_starts"] = reds; sig["red"] = reds
    except Exception: pass
    wm = (G._io("world") or (lambda: G._read(runs / "world_map.json", {})))() or {}
    fl = wm.get("flow") or {}; rs = wm.get("runs") or {}
    sig["blocked"] = [{"issue": n, "since": (rs.get(str(n)) or {}).get("last_ts") or 0, "owner_wait": "ready-for-human" in labs.get(n, set()), "run_cap": cap(n)} for n in fl.get("blocked_over_2h") or [] if n in labs]
    sig["fix2"] = [{"issue": n, "run_cap": cap(n)} for n in fl.get("two_fix_verdicts") or [] if n in labs]
    sig["needs_update"] = [{"issue": int(k)} for k in G._read(runs / "needs_update.json", {}) if str(k).isdigit() and int(k) in labs]
    try:
        import intake_cap
        c = intake_cap.counts([{**i, "created": WM._ep(i.get("createdAt"))} for i in opn + [x for x in (cache or {}).get("closed") or [] if isinstance(x, dict)]], now)
        top = [cr for cr, _ in c["top3"]]
        sig["cap"] = {"machine": c["class"]["machine"], "all": c["total"], "top_issues": [i["number"] for i in opn if now - WM._ep(i.get("createdAt")) <= 86400 and any(f"creator:{t}" in labs[i["number"]] for t in top)][:30]}
    except Exception: pass
    return sig

def tick(now, runs, cache=None, alarm=None):
    """Queues the fired triggers' tasks into the groomer's night queue; raises ONE alarm for an open, judgeable task not judged within 26 h. Never raises."""
    try:
        runs = Path(runs); st = load(runs)
        c = cache if cache is not None else (G._io("cache") or (lambda: __import__("ghcache").load() or {}))() or {}
        sig = signals(now, runs, c, st)
        t = G.tokens_today(now); frac = (t / G.CEILING) if t is not None else 0.0
        queued, fired, pauses, st2 = scan(sig, st, now, frac)
        for k in ("alarm_counts", "alarm_opens", "closed_seen", "reopens", "red_starts"):
            if k in st: st2[k] = st[k]
        gst = G._read(runs / G.STATE, {}); q = gst.setdefault("queue", {})
        for n, why in queued.items(): q.setdefault(str(n), {"ts": now, "why": why})
        live = {str(i["number"]) for i in c.get("open") or [] if isinstance(i, dict)}
        if live and c.get("open_complete", True):                       # #5228: closed tasks and PR numbers leave the queue; an empty, unreadable or partial list removes nothing
            for k in [k for k in q if k not in live]: del q[k]
        waited_at = gst.get("waited_at") or 0
        old = [k for k, v in q.items() if k in live and now - max(v.get("ts", now), waited_at) > QUEUE_ALARM_S]
        if old:                                                         # only what tonight's run would judge: not the ones the blocked-chain rule defers (rule 36)
            ctx = G.world(now, c); ctx["fp_of"] = lambda n: ""
            judgeable = set(G.scope_for("nightly", ctx, gst)); old = [k for k in old if int(k) in judgeable]
        if old and st2.get("queue_alarm_day") != G.day(now):
            st2["queue_alarm_day"] = G.day(now)
            (alarm or G._io("alarm") or (lambda s, x: None))("groom-queue", f"HYGIENE: {len(old)} task(s) queued by an event trigger were not judged within 26 h (e.g. #{old[0]}). Owner: orchestrator. Action: read .runs/groom_runs.jsonl; is the nightly run skipped?")
        G._write(runs / G.STATE, gst); st2["fired_log"] = ([{"ts": now, "t": f, "k": k} for f, k in fired] + (st.get("fired_log") or []))[:200]
        save(runs, st2)
        return fired
    except Exception: return []
