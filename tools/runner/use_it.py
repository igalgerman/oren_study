"""#2282 "use it or lose it": the week budget left at the weekly reset is lost. While budget is left (week below its hard stop, no stop) and the reset is under
`use_it_h` hours away (config, default 3; 0 = off), ready work gets lanes up to the config ceiling at once (also above the core plan's N_hi, also against the
pace brake): apply() runs in runner.governor_pass after the pace and before the owner override (his override still wins). Never sets a stop, never raises.
retry_tick(): a pass skipped by a rate limit or the budget guard is retried within 60 s (not at the next normal pass) while the window is open, ready work waits
and lanes are free; the retried pass reads ONLY its launch issue list with the owner login (ghcache.use_it_read, #911 percentage guard stays). idle_tick(): ONE alarm when lanes allowed > 3,
ready > 5 and busy = 0 for over 10 min; the text names the age of the usage read. fresh_read(): a usage read younger than 2 min is acted on at once."""
import time

DEFAULT_H = 3.0
RETRY_S = 60
IDLE_S = 600
READ_FRESH_S = 120

import json

def window(gv, now, ready, cfg=None):
    """pure: True while 'use it or lose it' holds: budget left, no stop, reset under use_it_h hours away, ready work known and waiting."""
    try:
        h = float((cfg or {}).get("use_it_h", DEFAULT_H))
        w, reset = gv.get("week_pct"), gv.get("week_reset")
        if h <= 0 or gv.get("stop") or w is None or reset is None or not ready: return False
        return float(w) < 100.0 and 0 < float(reset) - now < h * 3600
    except Exception: return False

def apply(gv, now, ready, cfg=None):
    """pure: -> gv with lanes = min(ready, ceiling) while the window is open (never fewer lanes than the decision already has)."""
    try:
        if not window(gv, now, ready, cfg): return gv
        n = int(gv.get("lanes") or 0)
        to = min(int(ready), int((cfg or {}).get("governor_ceiling", 16)))
        if to <= n and not gv.get("pace_brake"): return gv
        to = max(to, n)
        left = (float(gv["week_reset"]) - now) / 60
        out = {k: v for k, v in gv.items() if k != "pace_brake"}
        return {**out, "lanes": to, "rule": "use it or lose it",
                "why": f"use it or lose it: {100 - float(gv['week_pct']):.0f}% of the week left, {left:.0f} min to the reset, {ready} ready: {n} -> {to} lanes; {gv.get('why', '')}"}
    except Exception: return gv

def retry_tick(now, gv, live, st, retry, cfg=None, new_read=False):
    """-> new state. live = (ready, busy, lanes) or None. Calls retry() at most once per RETRY_S (a NEW usage read skips the wait) while the window is open and
    the lanes the rule would allow (apply(), not the old governor.json count) are not all busy."""
    st = dict(st or {})
    try:
        if not live: return st
        ready, busy, _ = live
        if not window(gv, now, ready, cfg) or busy >= int(apply(gv, now, ready, cfg).get("lanes") or 0): return st
        if not new_read and now - st.get("retry_at", 0) < RETRY_S: return st
        st["retry_at"] = now
        retry()
    except Exception: pass
    return st

def fresh_read(read_at, now):
    """pure: a usage read younger than 2 min."""
    return isinstance(read_at, (int, float)) and 0 <= now - read_at <= READ_FRESH_S

def new_read(read_at, st, now):
    """-> (is_new, state): a usage read younger than 2 min that this state has not acted on yet (the retry then runs at once)."""
    st = dict(st or {})
    if fresh_read(read_at, now) and read_at != st.get("read_seen"):
        st["read_seen"] = read_at; return True, st
    return False, st

def owner_route(runs, now):
    """True while the watchdog marked the window open (.runs/use_it_owner.json, valid 2 min): run_pass reads its launch issue list with the owner login (REST)."""
    import json
    try: return json.loads((runs / "use_it_owner.json").read_text(encoding="utf-8")).get("until", 0) > now
    except (OSError, ValueError, AttributeError): return False

def rest_issues(repo, run):
    """#2282: the pass's launch issue list by REST (`gh api repos/<repo>/issues`, the core pool), in the shape of `gh issue list --json`. run(cmd) -> (rc, out).
    -> (rc, json text). Pull requests are dropped; 2 pages of 100 = the same 200 limit."""
    out = []
    for page in (1, 2):
        rc, txt = run(["gh", "api", f"repos/{repo}/issues?state=open&per_page=100&page={page}"])
        if rc: return rc, txt
        try: items = json.loads(txt)
        except ValueError: return 1, txt
        out += [{"number": i["number"], "labels": [{"name": l["name"]} for l in i.get("labels") or []], "createdAt": i.get("created_at"), "updatedAt": i.get("updated_at"),
                 "title": i.get("title"), "body": i.get("body") or "", "author": {"login": (i.get("user") or {}).get("login", "")}} for i in items if "pull_request" not in i]
        if len(items) < 100: break
    return 0, json.dumps(out[:200])

def idle_tick(now, gv, live, read_at, st, alarm):
    """-> new state. alarm(rule, text) once per idle spell: lanes allowed > 3, ready > 5, busy = 0 for over 10 min."""
    st = dict(st or {})
    try:
        if not live: return st
        ready, busy, _ = live
        lanes = int(gv.get("lanes") or 0)
        if lanes > 3 and ready > 5 and busy == 0:
            since = st.setdefault("idle0_since", now)
            if now - since > IDLE_S and not st.get("idle0_alarmed"):
                st["idle0_alarmed"] = now
                age = f"{(now - read_at) / 60:.0f} min old" if isinstance(read_at, (int, float)) else "unknown age"
                alarm("USE-IT-IDLE", f"{lanes} lanes allowed, {ready} ready, 0 busy for {(now - since) / 60:.0f} min; usage read is {age}. "
                                     "Fix: check the pass log (rate limit / budget guard skips) and the usage reader")
        else:
            st.pop("idle0_since", None); st.pop("idle0_alarmed", None)
    except Exception: pass
    return st
