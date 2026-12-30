"""#844 watchdog alarms: ONE function for every alarm. The same rule + subject is sent at most once per `alert_repeat_minutes`
(config, 180); the next one carries a count ('x5 since HH:MM'). Routing: orchestrator live and healthy -> tell it; not running,
not reachable (hc send fails) or state error/approval/frozen in .runs/control_health.json (#890) -> a short Hebrew owner push
(owner_push.py: console notice, else the phone push; silent for info, #896) + the inspector (hc send, when it is up) and the alarm stays in the NEEDS-ATTENTION list.
The push text names only the rule and a sanitised subject, never issue titles or screen text. State: .runs/alerts.json."""
import atomic_io as AW   # #5692
import json, re, sys, time
from pathlib import Path
import runner as R

BAD_STATES = ("error", "approval", "frozen")
STATE = "alerts.json"

def every_min(): return float(R.CFG.get("alert_repeat_minutes", 180))

def _path(path=None): return path or (R.RUNS / STATE)

def load(path=None):
    try: d = json.loads(_path(path).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

KEEP_S = 7 * 86400

def prune(st, now):
    """#5692: drop the `items` entries nothing touched for KEEP_S. Of each rule the entry with the oldest `born` and the one with the latest `acted_at` stay:
    rule 27 reads the rule's age from them (board_rules.alarms_from_alerts). Nothing else in the state is dropped."""
    num = lambda e, k: e[k] if isinstance(e.get(k), (int, float)) else None
    items, keep = st.get("items") or {}, {}
    for key, e in items.items():
        if not isinstance(e, dict): continue
        for k, first in (("born", min), ("acted_at", max)):
            if num(e, k) is None: continue
            spot = (key.split("|")[0], k); old = keep.get(spot)
            if old is None or first(num(e, k), num(items[old], k)) != num(items[old], k): keep[spot] = key
    for key in [key for key, e in items.items() if isinstance(e, dict) and key not in keep.values()
                and now - max((num(e, k) or 0 for k in ("last", "first", "born", "acted_at")), default=0) > KEEP_S]: del items[key]

def _save(st, path=None, now=None):
    prune(st, time.time() if now is None else now)
    try: p = _path(path); p.parent.mkdir(parents=True, exist_ok=True); AW.write_text(p, json.dumps(st))
    except OSError: pass

def clean(s, n=30):
    """Subject/rule for the owner push: only a short id-like token (window name, #n); no titles, no screen text."""
    return re.sub(r"[^A-Za-z0-9#_.:\-]", "", str(s or "").replace(" ", "-"))[:n]

def state_of(name):
    """hc state of a control session ('live', 'gone', ...; '' when hc cannot be read)."""
    try:
        rc, out = R.hc("get", name, "--json", timeout=30)
        for line in reversed((out or "").strip().splitlines()):
            try: return str((json.loads(line) or {}).get("state") or "")
            except ValueError: continue
    except Exception: pass
    return ""

def hm(t): return time.strftime("%H:%M", time.localtime(t))

def stamped(t):
    """#4825: an alert to a control role starts with the Israel time (israel_time.fmt), so the role needs no israel_time.py call."""
    try: import israel_time; return f"{israel_time.fmt()} IL {t}"
    except Exception: return t

# ---------- pure ----------
def health_state(health, name):
    """The #890 file: {name: 'frozen'} or {name: {'state': 'frozen'}} -> the state string ('' when unknown)."""
    v = (health or {}).get(name)
    return str(v.get("state") if isinstance(v, dict) else v or "")

def orch_reachable(hc_state, health):
    return hc_state == "live" and health_state(health, "orchestrator") not in BAD_STATES

def digest_hours():
    """#1334: `alarm_digest_h` (3): non-urgent alarms to the orchestrator go in ONE message per this many hours; 0 = off (each at once)."""
    return float(R.CFG.get("alarm_digest_h", 3))

INSTANT_RULES = ("DUE-REACHED", "DUE-IGNORED", "STARVE", "LANES-COUNT", "IDLE-FREE", "STUCK", "WAITING", "CONTROL-START-FAILED", "CONTROL-MISMATCH", "CANARY", "MERGE-GAP", "MAIN-CUT", "D1-ROWS-READ", "D1-ROWS-WRITTEN", "D1-ROWS-BRAKE", "D1-SIZE", "D1-MOVE", "CF-DAILY-USAGE", "MIRROR-PAUSED", "ALL-PICKS-REFUSED", "ZERO-LANES", "POLLER-NAMES", "SERVER-DOWN", "SERVER-UP", "SERVER-LOGIN", "SERVER-CHECK", "PLACEMENT")      # #5056: no pick can start for 30 min: an action line at once; #3780: a paused mirror (and the lag of a paused mirror) is an action line at once, never only the digest; a stuck run, a window waiting for the owner, a control session that will not start, a broken flow step (canary files it as P0)
INSTANT_RE = re.compile(r"\bP0\b|main[ -]?(?:is )?red|OWNER|NEEDS YOU|PHONE PUSH|DUE REACHED", re.I)

DIGEST_RULES = ("STUCK-LIST",)      # #2885: the list of stuck issues is read from the digest, never a wake
NEVER_HELD = ("WAITS-NO-CARD",)    # #5056: no 24 h / unchanged hold; repeats at most every NEVER_HELD_EVERY_S while the issue still waits
NEVER_HELD_EVERY_S = 15 * 60
NO_PUSH = ("HEALTH-NO-TASK", "WAITS-NO-CARD", "PHONE-PUSH", "OWNER-ASKS-HIGH")        # #3933, #5654: a board gap or a high ask count is for the agents (the orchestrator, else the inspector copy); never a phone push to the owner; #1419: PHONE-PUSH is the failed phone push itself (a push of it would recurse)
NO_INSPECTOR = ("RESTARTED", "WAITING-REVIEW", "WAITING-FIX")       # #2885: restart news is never copied to the inspector (the watchdog log has it); #3695: the inspector does not review or merge, so WAITING-REVIEW/-FIX never go to it
COPY_NOTE = "[copy of an orchestrator alarm, not your task] "      # #3695: an inspector fallback copy says so
REFRESH_MARK = "refreshing.json"
REFRESH_MAX_S = 15 * 60      # #3695: a marker older than this is a dead refresh, not a running one

def mark_refreshing(role, runs, now):
    """#3695: handoff.py marks a role while its planned refresh runs (alarms to it wait for the fresh session)."""
    try:
        p = Path(runs) / REFRESH_MARK
        try: d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError): d = {}
        d[role] = now; p.write_text(json.dumps(d), encoding="utf-8")
    except OSError: pass

def clear_refreshing(role, runs):
    try:
        p = Path(runs) / REFRESH_MARK; d = json.loads(p.read_text(encoding="utf-8")); d.pop(role, None); p.write_text(json.dumps(d), encoding="utf-8")
    except (OSError, ValueError): pass

def refreshing(role, now, runs=None):
    """#3695: True while a fresh refresh marker of the role exists."""
    try: t = json.loads((Path(runs or R.RUNS) / REFRESH_MARK).read_text(encoding="utf-8")).get(role)
    except (OSError, ValueError, AttributeError): return False
    return isinstance(t, (int, float)) and 0 <= now - t < REFRESH_MAX_S

def usage_first_today(rule, st, now):
    """#2885: the first USAGE-* alarm of the local day stays instant; the later ones wait for the digest. Marks the day in st['usage_day']."""
    if not str(rule).startswith("USAGE-"): return None
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    first = st.get("usage_day") != day
    st["usage_day"] = day
    return first

def held(rule, text, st, now, dh):
    """#1334/#2885: True = the orchestrator copy waits for the digest."""
    if dh <= 0: return False
    if rule in DIGEST_RULES: return True
    u = usage_first_today(rule, st, now)
    if u is not None: return not u
    return not instant(rule, text)

def instant(rule, text):
    """#2748: the no-start (STARVE) and under-use (LANES-COUNT, IDLE-FREE) stall rules are named instant, not found by a word match; a 'CLEARED' line of them is not a stall."""
    if rule in INSTANT_RULES: return not (rule == "LANES-COUNT" and re.search(r"CLEARED|CHANGED", text or ""))      # #4290: a CLEARED or CHANGED lane line only says the state moved (no action): it goes in the digest, only an over-cap WARN wakes
    return bool(INSTANT_RE.search(text or ""))

# #3374 (alarm diet, 7 days of the factory journal): these rules had no recorded action and every incident closed only as quiet_24h, so they only cost messages.
# The check behind each one still runs and keeps its own log line / state; only the alarm is gone. Rule -> why. An alarm names its action and owner (FLOW.md).
REMOVED_RULES = {
    "REVIEW-GAP": "the watchdog already starts the cloud review itself; the alarm only repeated that (#3513: a failed start keeps one journal event, review_start_failed)",
    "startup-over-cap": "a file over its cap is trimmed by the next worker that edits it; no one acted on the alarm",
    "CONTEXT-OVER": "the handoff / restart (#1087, #3350) acts on its own; the line goes to the handoff log",
    "lane-cap-old": "the lane cap is read in the panel and the lane-count line; no one acted on the alarm",
    "PANEL-VIEW-OLD": "the watchdog copies a changed panel view into the mod folder itself and logs one line (#3398)",
    "LIVE-BUILD": "the deploy status already carries the build id; the alarm had no owner step (#3513: a mismatch keeps one journal event, live_build_mismatch)",
    "REPORT-UNREAD": "the report is on the reports page; an unread mark is not an incident",
    "REPORT-MISSING": "a missing report is caught by the next scheduled run; the alarm had no owner step",
    "graphql-calls": "the GitHub budget governor (ghcache) already limits the calls; the alarm had no owner step",
}

# #4486 rule 27: a noisy alarm nobody acted on in 30 days is removed at run time (state `removed` in alerts.json), never one of these kinds (idle, money, privacy, secrets, kid-safety, SOS, main-red)
NEVER_REMOVED_TOKENS = {"idle", "starve", "usage", "budget", "credit", "cost", "money", "paid", "spend", "billing", "privacy", "playdata", "secret", "secrets", "token", "key", "login",
                        "credential", "credentials", "kid", "child", "safety", "sos", "stuck", "canary", "server"}

def never_removed(rule):
    r = re.sub(r"[^a-z0-9]+", "-", str(rule or "").lower()).strip("-")
    return not r or bool(set(r.split("-")) & NEVER_REMOVED_TOKENS) or "main-red" in r or "lanes-count" in r or "play-data" in r or "name-leak" in r

def remove_rule(rule, reason, now=None, path=None):
    """Rule 27: remove an alarm rule at run time. -> False for a kind that is never removed. A removed rule sends nothing, keeps no state, counts nothing (like REMOVED_RULES)."""
    if never_removed(rule): return False
    st = load(path); st.setdefault("removed", {})[str(rule)] = {"reason": str(reason)[:200], "ts": time.time() if now is None else now}
    _save(st, path, now); return True

def mark_acted(rule, subject="", now=None, path=None):
    """Rule 27: someone did something about this alarm (the action named in its text). Every item of the rule (or the one subject) gets `acted_at`; the 30 days restart."""
    now = time.time() if now is None else now; st = load(path); hit = False
    for k, it in (st.get("items") or {}).items():
        if isinstance(it, dict) and k.split("|")[0] == rule and (not subject or k == f"{rule}|{subject}"): it["acted_at"] = now; hit = True
    if hit: _save(st, path, now)
    return hit

def own_usage(rule, subject):
    """The orchestrator's own usage alarm is dropped (#1334): the handoff/restart of #1087 does the work, the message only woke it."""
    return rule == "USAGE-ENTITY" and str(subject or "").startswith("orchestrator")

INSPECTOR_ONLY = ("STUCK-ITEM", "BOARD-MISMATCH", "USAGE-OVERUSE", "owner-q-state-unreadable", "CREATOR-SCORE", "HYGIENE", "GROOM-FAILED")    # #4343: a world map older than 26 h (world_map.stale_alarm), inspector only. #4315: the daily creator score alarm (never the orchestrator, never an owner push). #3278: an unreadable owner_q state goes to the inspector. #1587: the orchestrator cannot act on it (lanes already at the floor): digest / inspector only

def _queue(st, key, text, count, since, now):
    """#5232: one held alarm in the digest queue, with its key and time, so the send can merge repeats and age them."""
    dg = st.setdefault("digest", {}); dg.setdefault("first", now)
    dg.setdefault("items", []).append({"k": key, "t": now, "s": text, "n": count, "since": since})

LOOP_RULE = "loop-slow"      # #5232: the loop-time alarm (watchdog.loop_alarm): old ones say nothing about now
LEGACY_LOOP_RE = re.compile(r"WATCHDOG \(#2803\): one loop took")
LEGACY_REPEAT_RE = re.compile(r" x(\d+) since (\d\d:\d\d)$")

def _entry(it):
    """A queued item -> {key, kind, s, n, since, t}. A plain string is an item queued before #5232: no time (t None)."""
    if isinstance(it, dict):
        return {"key": it["k"], "kind": it["k"].split("|")[0], "s": it["s"], "n": it.get("n", 1), "since": hm(it.get("since", it["t"])), "t": it["t"]}
    m = LEGACY_REPEAT_RE.search(it)
    s = it[:m.start()] if m else it
    kind = LOOP_RULE if LEGACY_LOOP_RE.match(s) else s.split(":")[0][:40]
    return {"key": fingerprint(s), "kind": kind, "s": s, "n": int(m[1]) if m else 1, "since": m[2] if m else "", "t": None}

def merge_queue(items, now, hours):
    """#5232 pure: -> (entries, stale): repeats of one alarm are one entry (the latest text, the summed count), in order of their latest raise;
    a loop-time alarm older than one digest period (`hours`; also one with no time) is only counted."""
    out, stale = {}, 0
    for e in map(_entry, items):
        if hours > 0 and e["kind"] == LOOP_RULE and (e["t"] is None or now - e["t"] > hours * 3600): stale += e["n"]; continue
        old = out.pop(e["key"], None)
        if old: e["n"] += old["n"]; e["since"] = old["since"] or e["since"]
        out[e["key"]] = e
    return list(out.values()), stale

def flush_digest(tell, now=None, path=None, digest_h=None):
    """-> number of queued items consumed. ONE message with every held alarm once `digest_h` hours passed since the first; a failed send keeps them."""
    h = digest_hours() if digest_h is None else digest_h
    st = load(path); d = st.get("digest") or {}; items = d.get("items") or []
    now = time.time() if now is None else now
    if not items or (h > 0 and now - d.get("first", now) < h * 3600): return 0
    un = st.get("unchanged") or {}
    extra = ("\n- UNCHANGED REPEATS counted only (#3255): " + ", ".join(f"{k} x{n}" for k, n in sorted(un.items()))) if un else ""
    entries, stale = merge_queue(items, now, h)
    if stale: extra = f"\n- {stale} stale loop-time alarm(s) dropped, older than {h:g} h (#5232)" + extra
    # A queue written before #6525 can still contain the old forecast-only alarm.
    forecast = [e for e in entries if e["kind"] == "WEEK-FILL" and
                e["s"].lower().startswith(("week fill alarm:", "week fill: forecast back"))]
    entries = [e for e in entries if e not in forecast]
    if (entries or not forecast) and tell(digest_text(entries, extra)) not in (0, None): return 0
    if forecast:
        import notes
        for e in forecast: notes.board(e["s"])
    st["digest"] = {}; st["unchanged"] = {}; _save(st, path, now)   # #5232: nothing waits for a later digest
    return len(items)

DIGEST_MAX_CHARS = 6000      # #4794: one digest message stays far below the Windows command line limit (WinError 206, 32767 with hc's path and the handoff marker)

def _hint(e):
    """#5674: the `Do:` line of a held alarm. A rule that is normally instant is held only when its text needs no action (LANES-COUNT CLEARED): none."""
    rule, _, subject = e["key"].partition("|")
    return "" if rule in INSTANT_RULES else __import__("alarm_do").hint(rule, subject)

def digest_text(entries, extra=""):
    """#4794/#5232: -> the digest message of merged entries, at most DIGEST_MAX_CHARS: the newest in full, the rest counted by kind; one huge alarm is cut."""
    room = DIGEST_MAX_CHARS - 200 - len(extra[:1000])     # 200: the head line
    lines = [e["s"] + (f" x{e['n']}" + (f" since {e['since']}" if e["since"] else "") if e["n"] > 1 else "") for e in entries]
    lines = [l + _hint(e) for l, e in zip(lines, entries)]
    lines = [l if len(l) <= room - 1200 else l[:room - 1220] + " ... (cut, #4794)" for l in lines]
    if sum(len(l) + 3 for l in lines) > room: room -= 1200     # keep space for the by-kind summary
    shown = len(lines)
    while shown and room >= len(lines[shown - 1]) + 3: shown -= 1; room -= len(lines[shown]) + 3
    body = lines[shown:]
    if shown:
        kinds = {}
        for e in entries[:shown]: kinds[e["kind"]] = kinds.get(e["kind"], 0) + e["n"]
        by = ", ".join(f"{k} x{n}" for k, n in sorted(kinds.items(), key=lambda kv: (-kv[1], kv[0])))
        body.append(f"+{sum(kinds.values())} more, by kind: {by}"[:1100])
    return "\n- ".join([f"ALARM DIGEST ({sum(e['n'] for e in entries)}, #1334):"] + body) + extra[:1000]

# ---------- #3255: an unchanged alarm that was already answered gives no new turn ----------
OWNER_WAIT_RE = re.compile(r"owner scripts? pending|owner worker #\d+.*stale|OWNER ORDER #?\d+.*open|no owner merge-OK|waits? (?:for|on) the owner|owner card", re.I)
DUE_RE = re.compile(r"DUE REACHED", re.I)

def unchanged_hold_h():
    """#3255: `alarm_unchanged_hold_h` (24): the same key with the same cause is sent again only after this many hours; 0 = off (the old 180 min repeat)."""
    return float(R.CFG.get("alarm_unchanged_hold_h", 24))

def fingerprint(text):
    """#3255: the cause of an alarm: the text with plain numbers (counts, minutes, hours) masked; #n ids, words and head shas stay, so a new cause or head differs."""
    return re.sub(r"\s+", " ", re.sub(r"(?<![#\w])\d+(?:[.,:]\d+)*(?!\w)", "N", (text or "").lower())).strip()

def owner_wait(text): return bool(OWNER_WAIT_RE.search(text or ""))

def board_only(rule, text):
    """#4805: an owner wait whose card is already on the owner's list is a board count only: no orchestrator, inspector or phone message (nobody but the owner can act).
    A Tier R MERGE-GAP with a missing or unconfirmed card, SOS and main-red keep their route."""
    r, t = str(rule or ""), str(text or "")
    if re.search(r"main[ -]?(?:is )?red|\bSOS\b|\bP0\b", r + " " + t, re.I): return False
    if r == "owner-card-unseen": return True
    if r.startswith("OWNER-WORKER") and "BURN" not in r.upper(): return bool(re.search(r"stale", r + " " + t, re.I))
    return r == "MERGE-GAP" and "no owner merge-OK (the card is on the owner's list)" in t

def decide(st, key, now, every=None):
    """-> (send now?, count, since, new entry). n = repeats held back since the last send; a send reports n+1 and the time of the first held-back one."""
    every = every_min() if every is None else every
    e = dict(st.get(key) or {})
    if not e or now - e.get("last", 0) >= every * 60:
        n = e.get("n", 0)
        return True, n + 1, (e.get("first", now) if n else now), {"last": now, "n": 0}
    e["n"] = e.get("n", 0) + 1
    e.setdefault("first", now)
    return False, 0, 0, e

def due(rule, subject, now=None, path=None, refresh_runs=None):
    """#5056: would a raise of this NEVER_HELD rule be sent now (its 15 min passed, no planned refresh)? The caller does the alarm's slow work (nocard_fix) only then."""
    now = time.time() if now is None else now
    if refreshing("orchestrator", now, refresh_runs): return False
    return decide(load(path).get("items") or {}, f"{rule}|{subject}", now, NEVER_HELD_EVERY_S / 60)[0]

def push_text(rule, subject, count, since):
    t = f"⚠️ התראה: {clean(rule)}" + (f" · {clean(subject)}" if subject else "")
    return t + (f" ×{count} מאז {hm(since)}" if count > 1 else "")

def disarm_failed_text(pr, err):
    """#2972: the one text of a failed auto-merge disarm (runner.disable_auto and merge.py)."""
    return f"PR #{pr}: auto-merge is armed and could NOT be disarmed ({(err or '').strip()[:200]}); it may merge a head the guard refused"

# ---------- side effects ----------
def raise_alarm(rule, subject, text, info=False, now=None, path=None, journal_runs=None, **kw):
    """#2759: every alarm is also an incident of the factory journal (journal_events.incident_*): the same rule + subject while its incident is open is a repeat of it,
    never a new incident; each REAL send is one action. Only the real alert state (path None) or an explicit `journal_runs` (tests) is journalled. Never raises.
    -> 'told' | 'suppressed' | 'fallback' | 'inspector' (INSPECTOR_ONLY rule) | 'notice' | 'digested' | 'dropped'; see _raise_alarm."""
    now = time.time() if now is None else now
    out = _raise_alarm(rule, subject, text, info, now=now, path=path, **kw)
    if out in ACTED: _count_acted(rule, path, now)
    if out == "dropped" or (path is not None and journal_runs is None): return out
    try:
        import journal_events as E
        key = f"{rule}|{subject}"
        r = E.incident_open(journal_runs, key, "alarm", "alerts", "orchestrator", now, severity="info" if info else "warn", rule=clean(rule), event_on_repeat=out not in ("suppressed", "digested", "board"))
        if r and out not in ("suppressed", "digested", "board"): E.incident_action(journal_runs, key, f"alarm_{out}", now)
    except Exception: pass
    return out

ACTED = ("told", "fallback", "inspector", "notice")      # #3374: outcomes that really reached someone (a held repeat and the digest copy are not "acted on")

def _count_acted(rule, path=None, now=None):
    """#3374: per rule, how many raises were really sent; the nightly line prints opened/sent. Never raises."""
    try: st = load(path); a = st.setdefault("acted", {}); a[rule] = a.get(rule, 0) + 1; _save(st, path, now)
    except Exception: pass

def _raise_alarm(rule, subject, text, info=False, now=None, path=None, orch_state=None, health=None,
                tell=None, inspector=None, push=None, inspector_state=None, every=None, console=None, phone=None, digest_h=None, refresh_runs=None):
    """-> 'told' | 'suppressed' | 'fallback' | 'inspector' (INSPECTOR_ONLY rule, #1587) | 'notice' | 'digested' (held for the 3 h digest, #1334) | 'dropped'. tell(text)->rc, inspector(text)->rc, push(text, silent) are injectable (tests)."""
    now = time.time() if now is None else now
    key = f"{rule}|{subject}"
    if own_usage(rule, subject) or rule in REMOVED_RULES or rule in (load(path).get("removed") or {}): return "dropped"     # #3374: a removed rule sends nothing, keeps no state, counts nothing; #4486: also a rule removed at run time (rule 27)
    if rule not in INSPECTOR_ONLY and refreshing("orchestrator", now, refresh_runs): return "deferred"      # #3695: planned refresh: no state change, no copy, no push; the next raise reaches the fresh session
    st = load(path)
    counts = st.setdefault("counts", {}); counts[rule] = counts.get(rule, 0) + 1
    items = st.setdefault("items", {})
    if board_only(rule, text):      # #4805: the card is already on the owner's list: counted on the board, nobody is messaged
        b = st.setdefault("board", {}); b[key] = b.get(key, 0) + 1; _save(st, path, now); return "board"
    prev = items.get(key); fp = fingerprint(text); hold = 0 if rule in NEVER_HELD else unchanged_hold_h()
    send, count, since, e = decide(items, key, now, NEVER_HELD_EVERY_S / 60 if rule in NEVER_HELD else every)      # #5056: no long hold while the issue still waits (the 24 h per-issue hold of #4805 hid 4 waits for hours)
    reach = True
    if prev and hold > 0 and prev.get("fp") == fp:      # the hold is for a reachable orchestrator only: the owner push fallback keeps its repeats
        if orch_state is None: orch_state = state_of("orchestrator")
        if health is None: health = load(R.RUNS / "control_health.json")
        reach = orch_reachable(orch_state, health)
    if prev and hold > 0 and reach and prev.get("fp") == fp and not DUE_RE.search(text or ""):     # #3255: same key, same cause: counted only, until it changes or the hold passes
        if now - prev.get("last", 0) < hold * 3600:
            e = dict(prev); e["n"] = e.get("n", 0) + 1; e.setdefault("first", now); send = False
            u = st.setdefault("unchanged", {}); u[key] = u.get(key, 0) + 1
    elif prev and hold > 0 and not send and prev.get("fp") != fp and rule not in INSPECTOR_ONLY: send, count, since, e = True, prev.get("n", 0) + 1, prev.get("first", now), {"last": now, "n": 0}     # a new cause passes inside the repeat window too
    e["fp"] = fp
    e["born"] = (prev or {}).get("born", now)      # #4486 rule 27: the real age of the alarm (first raise), kept across repeats
    if prev and prev.get("acted_at"): e["acted_at"] = prev["acted_at"]
    items[key] = e
    if not send: _save(st, path, now); return "suppressed"
    if prev and hold > 0 and reach and owner_wait(text) and prev.get("fp") == fp:     # #3255: waits on the owner: after the first line only the inspector (the owner list has it)
        _save(st, path, now)
        try: (inspector or (lambda t: R.hc("send", "inspector", stamped(t), timeout=30)[0]))(text)
        except Exception: pass
        return "inspector"
    suffix = f" x{count} since {hm(since)}" if count > 1 else ""
    if rule in INSPECTOR_ONLY:     # #1587: never wakes the orchestrator
        _save(st, path, now)
        try: rc = (inspector or (lambda t: R.hc("send", "inspector", stamped(t), timeout=30)[0]))(text + suffix)
        except Exception as e: rc = f"{type(e).__name__}: {e}"
        if rc not in (0, None): print(f"[alerts] #2709: inspector send of {rule} failed: {str(rc)[:160]}", file=sys.stderr)
        return "inspector"
    tell = tell or (lambda t: R.hc("send", "orchestrator", stamped(t), timeout=30)[0])
    inspector = inspector or (lambda t: R.hc("send", "inspector", stamped(t), timeout=30)[0])
    push = push or _push
    if orch_state is None: orch_state = state_of("orchestrator")
    if health is None: health = load(R.RUNS / "control_health.json")
    if rule in NOTICE_RULES:       # #1067: console notice; no console yet -> the existing phone push path
        out = "notice"
        try: ok = (console or _console_notice)(text + suffix)
        except Exception: ok = False
        if not ok:
            try: (phone or _phone_push)(text + suffix)
            except Exception: pass
        dh = digest_hours() if digest_h is None else digest_h
        if orch_reachable(orch_state, health):
            usage_first_today(rule, st, now)       # #2885: the console/phone notice IS the first usage alarm of the day: mark the day
            if dh > 0 and not instant(rule, text):     # #1334: the orchestrator copy waits for the digest too (the console/phone notice stays at once)
                _queue(st, key, text, count, since, now)
            else: tell(text + suffix)
        _save(st, path, now); return out
    out = "told"
    dh = digest_hours() if digest_h is None else digest_h
    if held(rule, text, st, now, dh) and orch_reachable(orch_state, health):     # #1334; #2885: held for the digest; an unreachable orchestrator keeps the fallback route
        _queue(st, key, text, count, since, now)
        _save(st, path, now); return "digested"
    if orch_reachable(orch_state, health):
        if tell(text + suffix) not in (0, None): out = "fallback"          # hc send failed: not reachable after all
    else: out = "fallback"
    if out == "fallback" and refreshing("orchestrator", now, refresh_runs):      # #3695: the send failed because the refresh began meanwhile: keep it for the fresh session
        if prev is None: items.pop(key, None)
        else: items[key] = prev
        _save(st, path, now); return "deferred"
    if out == "fallback":
        items[key]["attention"] = rule
        ins_ok = rule not in NO_INSPECTOR and (inspector_state if inspector_state is not None else state_of("inspector")) == "live"
        if ins_ok:
            try: inspector(COPY_NOTE + text + suffix)
            except Exception: pass
        if rule not in NO_PUSH:
            try: push(push_text(rule, subject, count, since), info)
            except Exception: pass
    _save(st, path, now)
    return out

NOTICE_RULES = ("USAGE-IDLE", "PASS-LOCK", "HEALTH", "MERGE-GAP", "D1-ROWS-READ", "D1-ROWS-WRITTEN", "D1-SIZE", "D1-MOVE", "CF-DAILY-USAGE")   # #1067; #1223: a health red is ONE console notice

def send_inspector_alarm(text):
    """Send a one-shot script alarm. The caller persists successful delivery."""
    try:
        rc, out = R.hc("send", "inspector", stamped(text), timeout=30)
        return rc == 0 and not out.startswith("dropped by the spam gate")
    except Exception:
        return False

def _console_notice(text):
    """POST one notice to the console (owner_push.py); False when the console is not set up or refuses."""
    import owner_push; return owner_push.console_notice(text)

def _phone_push(text):
    """The existing phone push path (qwin.py, #390), see owner_push.py."""
    import owner_push; return owner_push.phone_push(text)

def _push(text, silent=False):
    import owner_push
    return owner_push.send(text, silent=silent)

def attention(now=None, path=None):
    """Alarms that went to the fallback and are still within their repeat window -> ['STUCK run-3', ...]."""
    now = time.time() if now is None else now
    return [k.replace("|", " ").strip() for k, e in sorted((load(path).get("items") or {}).items())
            if e.get("attention") and now - e.get("last", 0) < every_min() * 60]

def lines(now=None, path=None):
    a = attention(now, path)
    return ["NEEDS-ATTENTION (alarms, orchestrator not reachable): " + " · ".join(a)] if a else []

def alarm_incidents(hours=24, now=None, runs=None):
    """#3584 pure read of the factory journal: one dict per alarm incident that opened, was acted on or was resolved in the last `hours` h:
    {rule, opened, sends, state 'open'|'resolved', how, closed}. A repeat is not a second incident (one correlation id); no alarm text, no subject. Never raises."""
    now = time.time() if now is None else now
    try:
        import factory_journal as J
        evs = J.read(since=now - hours * 3600, source="alerts", runs=runs)
    except Exception: return []
    inc = {}
    for e in evs:
        cid, d = e.get("correlation_id"), e.get("detail") or {}
        if not cid or e.get("event") not in ("incident_open", "incident_action", "incident_resolved"): continue
        i = inc.setdefault(cid, {"rule": "?", "opened": None, "sends": 0, "state": "open", "how": None, "closed": None})
        if e["event"] == "incident_open": i["rule"], i["opened"] = d.get("rule") or "?", e["ts"]
        elif e["event"] == "incident_action": i["sends"] += 1
        else: i["state"], i["how"], i["closed"] = "resolved", d.get("resolution") or "unknown", e["ts"]
    return sorted(inc.values(), key=lambda i: i["opened"] or i["closed"] or 0)

def events_text(hours=24, now=None, runs=None):
    """#3584: one neutral line per alarm incident: rule, opened time, sends, state (rule name and times only)."""
    out = []
    for i in alarm_incidents(hours, now, runs):
        st = "open" if i["state"] == "open" else f"resolved: {i['how']} {hm(i['closed'])}"
        out.append(f"{i['rule']} opened {hm(i['opened']) if i['opened'] else '?'} sends {i['sends']} {st}")
    return "\n".join(out) or f"no alarm events in the last {hours} h"

def sent_resolved_line(hours=24, now=None, runs=None):
    """#3584: per rule `sent/resolved` counts (journal incidents) for the period; '' when there is none."""
    c = {}
    for i in alarm_incidents(hours, now, runs):
        r = c.setdefault(i["rule"], [0, 0]); r[0] += i["sends"]; r[1] += i["state"] == "resolved"
    return " · ".join(f"{r} {s}/{x}" for r, (s, x) in sorted(c.items()))

def night_line(path=None, reset=True, now=None, runs=None, hours=24):
    """#3374: one line for the night report: per rule `opened/sent` since the last report (opened = raised, sent = really reached someone; #3513: a send is not 'handled').
    #3584: then, from the journal incidents of the last 24 h, per rule `sent/resolved`, separately (a rule with sends and no close shows resolved 0)."""
    st = load(path); c = st.get("counts") or {}; a = st.get("acted") or {}
    if reset and c: st["counts"] = {}; st["acted"] = {}; _save(st, path, now)
    line = "ALARMS (since last report, opened/sent): " + (" · ".join(f"{r} {n}/{a.get(r, 0)}" for r, n in sorted(c.items())) if c else "none")
    sr = sent_resolved_line(hours, now, runs)
    return line + (f" | last {hours} h sent/resolved: " + sr if sr else "")

# ---------- #2885: how many alarms of which rule, from the watchdog log ----------
def wakeups(lines, now, hours=12):
    """#3255 pure: watchdog log lines -> how many alarms woke the orchestrator (outcome told or fallback) in the last `hours` h."""
    rep = alarm_report(lines, now, hours)
    return sum(n for d in rep.values() for o, n in d.items() if o in ("told", "fallback"))

def alarm_report(lines, now, hours=48):
    """pure: watchdog log lines (`YYYY-MM-DD HH:MM:SS alarm RULE SUBJECT: OUTCOME: text`) -> {rule: {outcome: count}} for the last `hours` h."""
    out = {}
    for l in lines:
        m = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) alarm (\S+) .*?: (\w+):", l)
        if not m: continue
        try: t = time.mktime(time.strptime(m[1], "%Y-%m-%d %H:%M:%S"))
        except ValueError: continue
        if now - hours * 3600 <= t <= now: d = out.setdefault(m[2], {}); d[m[3]] = d.get(m[3], 0) + 1
    return out

def report_text(rep, hours=48):
    """-> the report: a head line (total, rules, the most frequent rule) and one line per rule with its outcome counts."""
    tot = {r: sum(v.values()) for r, v in rep.items()}
    top = max(tot, key=lambda r: (tot[r], r)) if tot else ""
    head = f"ALARMS last {hours} h: {sum(tot.values())} in {len(tot)} rules" + (f"; most frequent: {top} {tot[top]}" if top else "")
    return "\n".join([head] + [f"- {r} {tot[r]} (" + ", ".join(f"{k} {n}" for k, n in sorted(rep[r].items())) + ")" for r in sorted(tot, key=lambda r: -tot[r])])

if __name__ == "__main__":
    if sys.argv[1:2] == ["acted"] and len(sys.argv) >= 3:      # #4486 rule 27: the orchestrator says it acted on an alarm: `python3 tools/runner/alerts.py acted <rule> [subject]`
        ok = mark_acted(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ""); print("marked" if ok else "no such alarm"); sys.exit(0 if ok else 1)
    if sys.argv[1:2] == ["events"]:      # #3584
        print(events_text(int(sys.argv[2]) if len(sys.argv) > 2 else 24)); sys.exit(0)
    if sys.argv[1:2] == ["report"]:
        h = int(sys.argv[2]) if len(sys.argv) > 2 else 48
        try: ls = (R.RUNS / "watchdog.log").read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError: ls = []
        print(report_text(alarm_report(ls, time.time(), h), h))
