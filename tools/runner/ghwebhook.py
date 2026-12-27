"""#1110 GitHub webhooks instead of polling. A small Cloudflare receiver (`/api/gh-webhook`, signature checked, at most one row a minute (#5818), no payload)
stores events; the watchdog pulls them from `/api/gh-events` (a call to our own site, not to GitHub) and refreshes the GitHub cache only when an event
arrived. Polling stays the fallback: the feed counts as live only while the last pull worked AND an event came in the last 24 h; otherwise (and at
the latest every SLOW_S) the normal refresh runs, so a broken webhook costs nothing. Keys/url: ~/.oren/console.json (read_key), same as console_mirror.
Setup (owner, once): Pages secret GH_WEBHOOK_SECRET + a repo webhook to <site>/api/gh-webhook (content type json, events issues/pull_request/issue_comment/check_suite/push)."""
import json, time
from pathlib import Path
import runner as R
import console_mirror as CM

SLOW_S = 120            # while live: refresh at most this rarely when no event came (ghcache MAX_AGE is 180 s)
LIVE_PULL_S = 180       # the last good pull must be this young
LIVE_EVENT_S = 86400    # and an event must have come within a day (proves the GitHub side is wired)
STATE = R.RUNS / "gh_webhook.json"

def _load():
    try: return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

def _save(s):
    try: STATE.parent.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(s), encoding="utf-8")
    except OSError: pass

def pull(now=None, http=None, conf=None):
    """Read new events since the cursor. -> number of new events, or None when the pull failed (never raises)."""
    now = time.time() if now is None else now
    c = (conf or CM.conf)()
    if not c or not c.get("read_key"): return None
    st = _load()
    code, body = (http or CM.http)("GET", c["url"].rstrip("/") + f"/api/gh-events?since={int(st.get('cursor', 0))}", c["read_key"])
    evs = body.get("events") if code == 200 and isinstance(body, dict) else None
    if not isinstance(evs, list): return None
    ids = [e["id"] for e in evs if isinstance(e, dict) and isinstance(e.get("id"), int)]
    st["last_pull"] = now
    if ids:
        st["cursor"] = max(ids + [int(st.get("cursor", 0))]); st["last_event"] = now; st["unseen"] = int(st.get("unseen", 0)) + len(ids)
    _save(st)
    return len(ids)

def live(now=None):
    now = time.time() if now is None else now
    st = _load()
    return now - st.get("last_pull", 0) <= LIVE_PULL_S and now - st.get("last_event", 0) <= LIVE_EVENT_S

def should_refresh(cache_age, now=None):
    """True = run the GitHub refresh now. Not live -> always (the old polling). Live -> on an unseen event, or when the cache is SLOW_S old."""
    if not live(now): return True
    return int(_load().get("unseen", 0)) > 0 or cache_age >= SLOW_S

def refreshed():
    st = _load(); st["unseen"] = 0; _save(st)
