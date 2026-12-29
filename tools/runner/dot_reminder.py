#!/usr/bin/env python3
"""#2195 reminder for tasks the dot created (add_task): a task blocked or waiting for the owner for 4 h gets ONE neutral line (ids and counts only), then at most one per 24 h,
never in quiet hours (config progress_quiet_hours), none once the task is done or unblocked. Reads the watchdog cache only (never gh).
State (private folder, never GitHub): <home>/dot_reminders.json (#3367: not dot_tasks.json, that is tiers.DotTasks) = {"tasks": {number: created_ts}, "since": {number: first seen waiting}, "sent": {number: ts}}."""
import json, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import dot_reads as DR, eta as E, ghcache, tiers as TI, localcfg, israel_time, progress_alarm, no_lane
FIRST_S, GAP_S = 4 * 3600, 24 * 3600

def _file(home=None): TI.split_dot_state(home); return TI.home(home) / "dot_reminders.json"

def load(home=None):
    try: d = json.loads(_file(home).read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    return {"tasks": d.get("tasks") or {}, "since": d.get("since") or {}, "sent": d.get("sent") or {}}

def save(d, home=None):
    p = _file(home); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(d), encoding="utf-8")

def record(out, home=None, now=None):
    """Called after a successful add_task: remember the new issue number (from its link) so it can be reminded about."""
    m = re.search(r"/issues/(\d+)", out or "") or re.search(r"(?m)^(?:created|issue)\b\D*#(\d+)", out or "", re.I)
    if not m: return None
    n = m[1]; d = load(home); d["tasks"][n] = now or time.time(); save(d, home); return int(n)

def _waiting(i, iss):
    l = [x["name"] if isinstance(x, dict) else x for x in i.get("labels", [])]
    return E._open(i) and bool([b for b in E.blockers(i) if E._open(iss.get(b))] or no_lane.held(l) or {"owner-merge", "ready-for-human"} & set(l))

def due(cache, tasks, st, now, quiet):
    """Pure. st = {"since": {n: first seen waiting}, "sent": {n: last reminder}}. -> 0 or 1 reminder line. The 4 h run from when the task was first SEEN
    blocked/waiting (cleared when it stops), not from its creation. Tracking goes on in quiet hours; only the sending is held."""
    since, sent = st.setdefault("since", {}), st.setdefault("sent", {})
    iss = {i["number"]: i for i in (cache.get("open") or []) + (cache.get("closed") or [])}
    ids = []
    for n in tasks:
        i = iss.get(int(n))
        if not i or not _waiting(i, iss): since.pop(n, None); sent.pop(n, None); continue
        since.setdefault(n, now)
        if now - since[n] < FIRST_S or n in sent and now - sent[n] < GAP_S: continue
        ids.append(n)
    if quiet or not ids: return []
    for n in ids: sent[n] = now
    return [f"Reminder: {len(ids)} task{'s' if len(ids) != 1 else ''} from the dot still blocked or waiting for the owner: " + ", ".join(DR.nameref(n, iss.get(int(n))) for n in ids[:8])]

def tick(send, home=None, now=None):
    """Bridge tick: cache fresh + something due -> send(line) once. Quiet hours from progress_quiet_hours."""
    now = now or time.time(); d = load(home)
    if not d["tasks"] or ghcache.freshness(now)[0] != "ok": return []
    try: spec = localcfg.load(HERE).get("progress_quiet_hours", "")
    except (OSError, ValueError): spec = ""
    quiet = progress_alarm.quiet_now(spec, int(israel_time.fmt(now)[11:13]))
    c = ghcache.load(); lines = due(c, d["tasks"], d, now, quiet)
    closed = {str(i["number"]) for i in c.get("closed") or []}
    for n in closed & set(d["tasks"]): d["tasks"].pop(n); d["since"].pop(n, None); d["sent"].pop(n, None)      # finished tasks are forgotten
    for l in lines: send(l)
    save(d, home); return lines
