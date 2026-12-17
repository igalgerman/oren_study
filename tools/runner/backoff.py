"""#842: one backoff helper for every watchdog job that keeps failing. A failed job waits 2, 4, 8 ... up to 60 min before
its next try; a success resets it. State in .runs/backoff.json (survives a restart). ONE alert when a job starts failing and
ONE when it recovers; nothing in between (the caller still logs every try). Pure functions take `now`; no sleeping."""
import json, time
import runner as R

FIRST_MIN, MAX_MIN = 2, 60
TRANSIENT_FIRST_S, TRANSIENT_MAX_S = 30, 120    # #3459: a transient error (HTML answer, cut-off JSON, connection error): 30 s, then at most 2 min

def _path(path=None): return path or (R.RUNS / "backoff.json")

def load(path=None):
    try: d = json.loads(_path(path).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def _save(st, path=None):
    try: p = _path(path); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass

def delay_min(fails): return min(MAX_MIN, FIRST_MIN * 2 ** max(0, fails - 1))

def delay_s(fails, transient=False):
    """#3459: seconds to wait after `fails` failures in a row: 2, 4 ... 60 min; a transient error only 30, 60, 120 s (never longer)."""
    if transient: return min(TRANSIENT_MAX_S, TRANSIENT_FIRST_S * 2 ** min(10, max(0, fails - 1)))
    return delay_min(fails) * 60

def due(job, now=None, path=None):
    """True when the job may try now (never failed, or its wait is over)."""
    now = time.time() if now is None else now
    return now >= float(load(path).get(job, {}).get("next", 0))

def failed(job, now=None, alert=None, path=None, quiet_min=None, reason="", transient=False):
    """A try failed: wait longer next time. Default: alert only on the first failure. #1098 quiet_min: alert ONCE, only when the
    job has been failing for quiet_min minutes or its wait reached 8 min; the text names the real next retry time.
    #1504 reason: the alert names why (the caller's exit code / last lines), never a bare 'started failing'."""
    now = time.time() if now is None else now
    st = load(path); e = st.get(job) or {"fails": 0}
    e["fails"] = int(e.get("fails", 0)) + 1
    e.setdefault("since", now)
    wait = delay_s(e["fails"], transient)
    e["next"] = now + wait
    if quiet_min is None: send = e["fails"] == 1
    else: send = not e.get("alerted") and (now - e["since"] >= quiet_min * 60 or wait >= 8 * 60)
    if send: e["alerted"] = True
    st[job] = e; _save(st, path)
    if send and alert:
        if quiet_min is None: alert(f"WATCHDOG: {job} started failing; retrying with backoff (2, 4, 8 ... 60 min)" + (f". Reason: {reason}" if reason else ""))
        else: alert(f"WATCHDOG: {job} failing since {time.strftime('%H:%M', time.localtime(e['since']))}; next retry {time.strftime('%H:%M', time.localtime(e['next']))}" + (f". Reason: {reason}" if reason else ""))

def ok(job, now=None, alert=None, path=None, quiet_min=None):
    """A try worked: reset; one alert only if the job was failing (#1098 quiet_min: only if the failing alert was sent)."""
    st = load(path)
    if job not in st: return
    was = st[job].get("alerted")
    del st[job]; _save(st, path)
    if alert and (quiet_min is None or was): alert(f"WATCHDOG: {job} recovered")

def lines(now=None, path=None):
    """Dashboard lines for jobs that are backing off."""
    now = time.time() if now is None else now
    out = []
    for job, e in sorted(load(path).items()):
        if float(e.get("next", 0)) > now: out.append(f"backoff: {job} next try {time.strftime('%H:%M', time.localtime(e['next']))}")
    return out
