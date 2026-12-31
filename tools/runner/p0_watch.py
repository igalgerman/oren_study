"""#4371 P0 watch: an open P0 issue with no running worker for 2 h -> ONE message to the orchestrator naming the reason.
Reasons: no ready label, blocked, parked, waiting PR (review / red / merge), lanes full or waiting to start. Same P0 + same reason is not repeated;
a changed reason alarms again; a P0 that gets a worker (in-progress) or closes is forgotten. State .runs/p0_watch.json. Runs from watchdog.due_tick. Names issues only. Test: test_p0_watch.py"""
import atomic_io as AW
import json, os, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
EVERY_S = 600
WAIT_S = 2 * 3600

def _runs(): return Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
def _load():
    try: d = json.loads((_runs() / "p0_watch.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    return d if isinstance(d, dict) else {}
def _save(st):
    p = _runs() / "p0_watch.json"; p.parent.mkdir(parents=True, exist_ok=True); AW.write_text(p, json.dumps(st))
def _alarm(rule, subject, text):
    import watchdog; watchdog.alarm(rule, subject, text)

def _labels(i): return {l["name"] if isinstance(l, dict) else l for l in i.get("labels") or []}

def reason(i, open_issues, prs):
    """pure: why this open P0 has no worker -> short text, or None when a worker (in-progress) or a review runs."""
    lb = _labels(i); n = i["number"]
    if "in-progress" in lb: return None
    if "parked" in lb: return "parked"
    if held := [l for l in ("blocked", "verifying", "stuck", "waiting-owner") if l in lb]: return f"{held[0]} (label)"
    import gap_check
    try:
        if gap_check.blocked_fact(i.get("body") or "", open_issues): return "blocked (open Blocked by)"
    except Exception: pass
    pr = next((p for p in prs if p.get("state", "OPEN") == "OPEN" and re.fullmatch(r"lane/%d" % n, p.get("headRefName") or "")), None)
    if pr: return f"waiting PR #{pr.get('number')} (review, red check or merge)"
    if "ready-for-agent" not in lb: return "no ready-for-agent label"
    return "ready but no lane started it (lanes full or waiting to start)"

def tick(cache=None, alarm=None, now=None, st=None):
    """One pass -> [issue numbers alarmed now]; None when there is no cache. st=None: state on disk."""
    alarm, now = alarm or _alarm, (time.time() if now is None else now)
    if cache is None: import ghcache; cache = ghcache.load()
    if not cache: return None
    disk = st is None; st = _load() if disk else st
    open_ = cache.get("open") or []; prs = cache.get("prs") or []
    p0 = [i for i in open_ if "P0" in _labels(i)]
    seen, sent = set(), []
    for i in p0:
        if "verifying" in _labels(i):
            from due import due_of
            dated = due_of(i.get("body"))
            if dated and now < dated[1]: continue
        n = str(i["number"]); why = reason(i, open_, prs)
        if why is None: continue
        seen.add(n)
        row = st.setdefault(n, {"since": now, "reason": why, "alerted": None})
        if row["reason"] != why: row["reason"] = why        # the clock keeps running; only a changed reason can alarm again
        if now - row["since"] >= WAIT_S and row["alerted"] != why:
            alarm("P0-NO-WORKER", f"#{n}", f"P0 #{n} has had no running worker for over 2 h: {why}. Fix it or start it.")
            row["alerted"] = why; sent.append(int(n))
    for n in [k for k in st if k not in seen]: del st[n]      # working, closed or waiting for a dated reading
    if disk: _save(st)
    return sent
