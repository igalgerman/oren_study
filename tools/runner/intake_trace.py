#!/usr/bin/env python3
"""#2354 Intake chain for requests that become issues (Roy/Dot ADD TASK): request id -> issue number -> label state, kept in ONE place
(<home>/intake_trace.json, private folder, never GitHub), a receipt line for the sender, and ONE alarm (Slack inspector + dot) for an issue made from a
request that has neither `needs-triage` nor `ready-for-agent` after 30 min. `needs-triage` is the Inbox for add_task (docs/agents/triage-labels.md).
Reads the watchdog cache only (never gh). Ids and counts only in the lines."""
import json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import ghcache, tiers as TI
WAIT_S = 30 * 60
OWNED = {"needs-triage", "ready-for-agent"}

def _file(home=None): return TI.home(home) / "intake_trace.json"

def load(home=None):
    try: d = json.loads(_file(home).read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    return d if isinstance(d, dict) else {}

def save(d, home=None):
    p = _file(home); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(d), encoding="utf-8")

def record(rid, out, label="needs-triage", home=None, now=None):
    """After a successful add_task: request id -> issue number (from its link) -> label state. -> the number or None."""
    m = re.search(r"/issues/(\d+)", out or "") or re.search(r"(?m)^(?:created|issue)\b\D*#(\d+)", out or "", re.I)
    if not rid or not m: return None
    d = load(home); d[rid] = {"issue": int(m[1]), "label": label, "at": now or time.time()}; save(d, home)
    try:
        import journal_events; journal_events.intake(None, int(m[1]), rid, label, now)      # #2758: intake in the factory journal; never raises
    except Exception: pass
    return int(m[1])

def receipt(rid, number, label): return f"Receipt: request {rid} -> #{number} ({label})"

def due(cache, trace, st, now):
    """Pure. st = {rid: True} for the alarms already sent. -> alarm lines for issues made from a request that have neither owner label after WAIT_S."""
    iss = {i["number"]: i for i in (cache.get("open") or [])}
    out = []
    for rid, r in trace.items():
        i = iss.get(r.get("issue"))
        if not i or st.get(rid) or now - r.get("at", now) < WAIT_S: continue
        if OWNED & {x["name"] if isinstance(x, dict) else x for x in i.get("labels", [])}: continue
        st[rid] = True
        out.append(f"INTAKE NO OWNER (#2354): issue #{r['issue']} from request {rid} has neither needs-triage nor ready-for-agent after {WAIT_S // 60} min")
    return out

def tick(send, send_dot=None, home=None, now=None):
    """Watchdog/bridge tick: fresh cache + something due -> send(line) (Slack inspector) and send_dot(line) once per issue."""
    now = now or time.time(); d = load(home)
    if not d or ghcache.freshness(now)[0] != "ok": return []
    st = {k: True for k, v in d.items() if v.get("alarmed")}
    lines = due(ghcache.load(), d, st, now)
    for k in st: d[k]["alarmed"] = True
    for l in lines:
        send(l)
        if send_dot: send_dot(l)
    if lines: save(d, home)
    return lines
