"""#2282 "use it or lose it" window (#3751: the lane RAISE is deleted; the queue size only limits the lane count, never raises it). window() = budget left, no stop,
the reset under `use_it_h` hours away (config, default 3; 0 = off), ready work waiting: it only gates the quick retry and the idle alarm below, both reading the
formula's lane count (governor.json). retry_tick(): a pass skipped by a rate limit or the budget guard is retried within 60 s (not at the next normal pass) while the window is open, ready work waits
and lanes are free; the retried pass reads ONLY its launch issue list with the owner login (ghcache.use_it_read, #911 percentage guard stays). idle_tick(): ONE alarm when lanes allowed > 3,
ready > 5 and busy = 0 for over 10 min; the text names the age of the usage read. fresh_read(): a usage read younger than 2 min is acted on at once."""
import time

DEFAULT_H = 3.0
RETRY_S = 60
IDLE_S = 600
READ_FRESH_S = 120

import json

def window(gv, now, ready, cfg=None):
    """pure: True while the window holds: budget left, no stop, reset under use_it_h hours away, ready work known and waiting."""
    try:
        h = float((cfg or {}).get("use_it_h", DEFAULT_H))
        w, reset = gv.get("week_pct"), gv.get("week_reset")
        if h <= 0 or gv.get("stop") or w is None or reset is None or not ready: return False
        return float(w) < 100.0 and 0 < float(reset) - now < h * 3600
    except Exception: return False

def retry_tick(now, gv, live, st, retry, cfg=None, new_read=False):
    """-> new state. live = (ready, busy, lanes) or None. Calls retry() at most once per RETRY_S (a NEW usage read skips the wait) while the window is open and
    the formula's lanes (gv["lanes"]) are not all busy."""
    st = dict(st or {})
    try:
        if not live: return st
        ready, busy, _ = live
        if not window(gv, now, ready, cfg) or busy >= int(gv.get("lanes") or 0): return st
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
    -> (rc, json text). Pull requests are dropped; all open issues, 100 per page (#3874)."""
    out = []
    for page in range(1, 51):
        rc, txt = run(["gh", "api", f"repos/{repo}/issues?state=open&per_page=100&page={page}"])
        if rc: return rc, txt
        try: items = json.loads(txt)
        except ValueError: return 1, txt
        out += [{"number": i["number"], "labels": [{"name": l["name"]} for l in i.get("labels") or []], "createdAt": i.get("created_at"), "updatedAt": i.get("updated_at"),
                 "title": i.get("title"), "body": i.get("body") or "", "author": {"login": (i.get("user") or {}).get("login", "")}} for i in items if "pull_request" not in i]
        if len(items) < 100: break
    return 0, json.dumps(out)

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
