"""#3293 daily backlog upkeep, run by the watchdog (nightly_tick), no model, no new service. Once a day at UPKEEP_HOUR:
1. needs-triage issues older than 1 h -> ONE message to the inbox (P-level, Acceptance list, lane).
2. stale issues closed ONLY with evidence and a comment: a merged PR (> 24 h ago) said Fixes/Closes #n; an exact duplicate title (the newer one).
   Never an issue labelled owner-order / owner-decision / ready-for-human / in-progress / core / game (a game issue closes with its LIVE line, #1343).
3. ready work below what the lanes can use in 24 h -> ONE message to the orchestrator (file tasks from the open audits).
4. ONE summary line in the watchdog log. No run for 26 h -> ONE alarm. State keys live in nightly.state.json (upkeep_*)."""
import no_lane as NL
import calendar, json, re, time
import nightly as N

UPKEEP_HOUR, PER_LANE, IDLE_H, TRIAGE_MIN_H, STALE_H = 7, 2, 26, 1, 24
PROTECTED = {"owner-order", "owner-decision", "ready-for-human", "in-progress", "core", "game", "owner-reported", "retro", "health"}
GH = N.gh   # tests swap in a fake

def _ts(iso):
    try: return calendar.timegm(time.strptime(str(iso)[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError: return 0

def _labels(i): return {l["name"] if isinstance(l, dict) else l for l in i.get("labels") or []}

def triage_list(issues, now):
    return sorted(i["number"] for i in issues if "needs-triage" in _labels(i) and now - _ts(i.get("createdAt")) > TRIAGE_MIN_H * 3600)

def merged_fixes(issues, prs, now, reopened=lambda n, merged_at: False):
    """-> [(issue, pr)]: an open, unprotected issue named by 'Fixes/Closes #n' (bare, or this repo's own ref) of a PR merged more than
    STALE_H ago. An issue reopened after the merge is skipped: the runner reopens on purpose (no CAUSES #1626, no LIVE proof #1343)."""
    open_ok = {i["number"] for i in issues if not _labels(i) & PROTECTED}
    out = {}
    for p in prs:
        if not p.get("mergedAt") or now - _ts(p["mergedAt"]) < STALE_H * 3600: continue
        for n in re.findall(r"(?i)\b(?:fixes|closes)\s+(?:" + re.escape(N.R.REPO) + r")?#(\d+)", p.get("body") or ""):
            if int(n) in open_ok and int(n) not in out and not reopened(int(n), _ts(p["mergedAt"])): out[int(n)] = p["number"]
    return sorted(out.items())

def reopened_after(n, merged_at):
    """True when the issue has a 'reopened' event after the merge (unreadable events count as reopened: do not close)."""
    ev = _json("api", f"repos/{N.R.REPO}/issues/{n}/events?per_page=100")
    return ev is None or any(e.get("event") == "reopened" and _ts(e.get("created_at")) > merged_at for e in ev)

def duplicates(issues):
    """-> [(newer, older)] for an exact (case/space-insensitive) title match; owner-labelled issues are never closed."""
    seen, out = {}, []
    for i in sorted(issues, key=lambda i: _ts(i.get("createdAt"))):
        k = " ".join(str(i.get("title", "")).lower().split())
        if k.startswith("polish backlog (") : continue  # #4394: rolling lists share one title by design
        if k in seen and not _labels(i) & PROTECTED: out.append((i["number"], seen[k]))
        else: seen.setdefault(k, i["number"])
    return sorted(out)

def ready_count(issues):
    return sum(1 for i in issues if {"ready-for-agent"} <= _labels(i) and not _labels(i) & ({"blocked", "in-progress"} | NL.NO_LANE))

def shortage(ready, lanes):
    need = lanes * PER_LANE
    return need if ready < need else None

def summary(nt, ns, nd, ready, need):
    return f"BACKLOG UPKEEP: triage {nt} sent, closed {ns} stale + {nd} duplicate, ready {ready}/{need} needed"

def due(now, st, hour=UPKEEP_HOUR):
    return time.localtime(now).tm_hour >= hour and st.get("upkeep_day") != time.strftime("%Y-%m-%d", time.localtime(now))

def missed(now, st):
    last = st.get("upkeep_at")
    return bool(last) and now - last > IDLE_H * 3600

def _json(*a):
    rc, out = GH(*a)
    return json.loads(out) if rc == 0 and out.strip() else None

def tick(now, send, alarm, log, lanes=6, hour=UPKEEP_HOUR):
    """Watchdog step. send(who, text) -> rc. -> the summary line, or None when nothing ran. Never raises."""
    try:
        st = N.load_state()
        if not st.get("upkeep_at"): st["upkeep_at"] = now; N.save_state(st)      # first sight: the 26 h clock starts, a hook that never runs still alarms
        if missed(now, st) and st.get("upkeep_alarm") != st.get("upkeep_at"):
            st["upkeep_alarm"] = st["upkeep_at"]; N.save_state(st)
            alarm("BACKLOG-UPKEEP-IDLE", "backlog-upkeep", f"BACKLOG UPKEEP: no run for {IDLE_H} h (watchdog.log has the reason). The orchestrator checks it. No owner step.")
        if not due(now, st, hour): return None
        issues = _json("issue", "list", "--state", "open", "--limit", "5000", "--json", "number,title,labels,createdAt,body")
        prs = _json("pr", "list", "--state", "merged", "--limit", "100", "--json", "number,mergedAt,body")
        if issues is None or prs is None: return None          # GitHub unreadable: next tick
        tri = triage_list(issues, now)
        if tri: send("inbox", "WATCHDOG: triage now (needs-triage > 1 h): " + " ".join(f"#{n}" for n in tri) + ". Give each a P-level, an Acceptance list and a lane.")
        ns = nd = 0
        for n, pr in merged_fixes(issues, prs, now, reopened_after):
            if GH("issue", "close", str(n), "--comment", f"Closed by the daily backlog upkeep (#3293): PR #{pr} merged with a Fixes line for this issue, more than {STALE_H} h ago.")[0] == 0: ns += 1
        for n, old in duplicates(issues):
            if GH("issue", "close", str(n), "--comment", f"Closed by the daily backlog upkeep (#3293): duplicate of #{old} (same title).")[0] == 0: nd += 1
        ready = ready_count(issues); need = shortage(ready, lanes)
        if need: send("orchestrator", f"WATCHDOG: ready work is low ({ready} ready, the lanes can use ~{lanes * PER_LANE} in 24 h). File tasks from the open audits (duplicate check first).")
        line = summary(len(tri), ns, nd, ready, lanes * PER_LANE)
        st = N.load_state(); st.update(upkeep_day=time.strftime("%Y-%m-%d", time.localtime(now)), upkeep_at=now); N.save_state(st)
        log(line); return line
    except Exception as e:
        log(f"backlog upkeep failed: {e!r}"[:200]); return None
