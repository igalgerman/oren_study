"""#1333 (step 1 of #1332): ONE daily usage line, report only (no lane, freeze or model decision reads it). Runs from the watchdog's
usage_tick, so it also runs while the runner is frozen. The five measures (a missing source = 'unknown', never 0):
  1. week points used since the pace day began (pace.day_bounds, #1387; 'last 24 h' when no weekly reset is known) against DAILY_BUDGET (14)   (usage_hist `week`)
  2. points per busy agent-hour                                    (usage_hist `busy` x time between samples)
  3. share of the control sessions in the recorded tokens          (usage_sessions.jsonl hook records + cloud proxy estimate from stats.jsonl, #1285)
  4. size of the start-up prompt (#3331): the mean of the FIRST assistant turn of each session in the window (input + cache read + cache creation
     tokens, `first_ctx` on the hook records; one reading per session). It never reads the `context` of a SessionStart record: that is the OLD
     transcript of a resumed or compacted session (314k-367k) or 0 for a new one. It is never 'unknown': no reading shows the last known value
     with its age, or the named reason (no session in the window, or sessions without a first-turn record = an ALARM on the line)
  5. local (non-cloud) tokens per 1 point
Output: .runs/usage_report.txt (one line appended per day) + the line to the orchestrator. Off: config `usage_report = false`."""
import json, os, time
from pathlib import Path
import usage_monitor as M
import lane_cost   # #2437: the burn definition shared with the governor
import pace   # #1337: the daily target lives in pace.py + config usage_pace_daily only

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
def _cfg():
    try: import localcfg; return localcfg.load(HERE)   # #1837
    except (OSError, ValueError): return {}

DAY, DAILY_BUDGET = 86400, pace.daily(_cfg())   # the same value the governor's pace uses (config usage_pace_daily, default pace.DEFAULT_DAILY)
CONTROL = ("orchestrator", "inbox", "inspector", "executor")

def burn_per_agent_h(hist, now, span):
    """#2437: the SAME function the governor's cost uses (lane_cost.burn_per_agent_h). The old report number was all week points over all busy
    hours of every pair of samples (gaps, the control use and stage runs left out of the divisor), which read about 0.14 against the governor's
    0.31-0.62; both now count the same samples (no gap over 1 h, the control use taken out, stage runs as agents)."""
    return lane_cost.burn_per_agent_h(hist, now, span)

def window(week_reset, now):
    """pure (#1387): -> (start, label) of the window the week points are counted in: the pace day containing `now` (the SAME day boundary as the
    pace target of #1337, pace.day_bounds: it starts at the weekly reset's time of day), labelled 'since MM-DD HH:MM'; no week reset known (or already past):
    the last 24 h, labelled 'last 24 h'."""
    if not isinstance(week_reset, (int, float)) or week_reset <= now: return now - DAY, "last 24 h"
    start = pace.day_bounds(week_reset, now)[0]
    return start, "since " + time.strftime("%m-%d %H:%M", time.localtime(start))

def measures(hist, sess, now, week_reset=None, roles=None):
    """pure: usage_hist samples + usage_sessions records -> the five numbers (None = unknown) + `window` (the label of the week-points window)."""
    start, label = window(week_reset, now)
    pts = M.week_burn(hist, now, now - start)
    rows = sorted((h for h in hist if start <= h.get("at", 0) <= now), key=lambda h: h["at"])
    day = [r for r in sess if r.get("ts", 0) >= start]       # every measure of the line uses the same window
    by = M.session_tokens(day)
    total = sum(t for _, t in by.values())
    first = {}      # #3331: one reading per session: its first assistant turn (the largest first_ctx a line of it carries)
    for r in day:
        if (r.get("first_ctx") or 0) > 0: first[r.get("session") or "?"] = max(first.get(r.get("session") or "?", 0), r["first_ctx"])
    ctx = list(first.values())
    origin = {}
    for r in day: origin[r.get("session") or "?"] = r.get("origin") or origin.get(r.get("session") or "?", "")
    local = sum(t for s, (_, t) in by.items() if origin.get(s) == "local")
    cs, ins, note = 100.0 * sum(t for r, t in by.values() if r in CONTROL) / total if total else None, \
        100.0 * sum(t for r, t in by.values() if r == "inspector") / total if total else None, None
    w = __import__("usage_roles").week(roles or {})      # #3332: the hook records miss the inspector; the per-role tokens (the ROLES line) are the better source
    tot = sum(a["tokens"] for a in w.values())
    if tot > 0:
        cr = sorted(r for r in w if r in CONTROL and w[r]["tokens"] > 0)
        cs, ins = 100.0 * sum(w[r]["tokens"] for r in cr) / tot, 100.0 * w.get("inspector", {}).get("tokens", 0) / tot
        note = f"{len(roles['days'])}d role tokens, counted: " + ", ".join(cr or ["none"])
    return {"week_pts": pts, "window": label, "control_note": note,
            "pts_per_busy_h": burn_per_agent_h(hist, now, now - start),
            "control_share": cs,
            "inspector_share": ins,   # #1338: target <= 10%
            "prompt_size": sum(ctx) / len(ctx) if ctx else None, "prompt_n": len(ctx),
            "sessions": len({r.get("session") or "?" for r in day if r.get("event") in ("Stop", "SubagentStop", "SessionStart") and not r.get("proxy")}),
            "local_per_pt": local / pts if pts and pts > 0 and total else None}

def ago(secs):
    """pure (#3331): 'N h ago' under two days, else 'N days ago'."""
    return f"{max(1, round(secs / 3600))} h ago" if secs < 2 * DAY else f"{round(secs / DAY)} days ago"

def prompt_text(m, now):
    """pure (#3331): the start-up prompt part of the line. A reading (what is counted), else the last known value with its age, else a named reason.
    Sessions that ran without any first-turn record = ALARM (the hook or the transcript is not recording)."""
    k = lambda v: f"{v / 1000:.0f}k"
    last = m.get("prompt_last")
    if m.get("prompt_size") is not None:
        return f"start-up prompt {k(m['prompt_size'])} (first turn of each session, input+cache, {m.get('prompt_n', 0)} sessions)"
    why = (f"ALARM {m['sessions']} session{'s' if m['sessions'] != 1 else ''} without a first-turn record" if m.get("sessions")
           else "no session started in this window")
    if last: return f"start-up prompt {k(last[0])} (last reading {ago(now - last[1])}; none now: {why})"
    return f"start-up prompt no reading yet ({why})"

def line(m, now):
    f = lambda k, fmt: "unknown" if m.get(k) is None else fmt(m[k])
    return (f"USAGE {time.strftime('%Y-%m-%d', time.localtime(now))}: week points " + m.get("window", "last 24 h") + " " + f("week_pts", lambda v: f"{v:.1f}/{DAILY_BUDGET:g}")
            + " | per busy agent-hour " + f("pts_per_busy_h", lambda v: f"{v:.2f}")
            + " | control share " + f("control_share", lambda v: f"{v:.0f}% of " + (f"{m['control_note']}" if m.get("control_note") else "recorded tokens incl. cloud estimate (#1285)"))      # #1387/#1285
            + ("" if m.get("control_share") is None or m.get("inspector_share") is None else f" (inspector {m['inspector_share']:.0f}%)")   # #1338
            + " | " + prompt_text(m, now)
            + " | local tokens per point " + f("local_per_pt", lambda v: f"{v:.0f}")
            + ("" if m.get("empty_wakeups") is None else f" | empty orchestrator wake-ups {m['empty_wakeups']} (last 24 h)")      # #1751
            + ("" if m.get("page_answers") is None else f" | question page answers {m['page_answers']} (last 24 h)")      # #2562
            + ("" if m.get("waiting") is None else " | " + __import__("waitcp").line(m["waiting"]))      # #2471
            + ("" if "wasted" not in m else " | " + __import__("wasted").text(m["wasted"])))      # #1756: dead / stuck / restarted runs

def to_private(rid, text):
    """#2493 the finished report goes to the PRIVATE dot channel through the outbox op `report` (what `slack_io.py report --id --text --as inspector` queues; the bridge refuses a channel that is not the private allow-listed one, #2440). Queue only, no wait."""
    import slack_io; slack_io.queue_as({"op": "report", "id": rid, "text": text}, "inspector")

def tick(tell=print, now=None, enabled=True, report=None):
    """Watchdog hook: at most once a day. -> the line, or None (off, not due, or any error: never raises, changes nothing else)."""
    if not enabled: return None
    now = now or time.time()
    try:
        st = json.loads((RUNS / "usage_report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    try:
        if now - st.get("at", 0) < DAY: return None
        try: wr = json.loads((RUNS / "governor.json").read_text(encoding="utf-8")).get("week_reset")
        except (OSError, ValueError, AttributeError): wr = None
        m = measures(M.jsonl("usage_hist.jsonl", now - DAY), M.records_with_cloud(now - DAY), now, wr, __import__("usage_roles").load(RUNS))
        try:        # #3331: the last known reading lives in its own file (the daily state file has only the time of the last report)
            lp = RUNS / "usage_prompt_last.json"
            if m.get("prompt_size") is not None: lp.write_text(json.dumps({"value": m["prompt_size"], "at": now}), encoding="utf-8")
            else:
                d = json.loads(lp.read_text(encoding="utf-8")); m["prompt_last"] = (d["value"], d["at"])
        except (OSError, ValueError, KeyError): pass
        try:
            import wakeups; m["empty_wakeups"] = wakeups.count(now, 24, RUNS)      # #1751
        except Exception: pass
        try:
            import qwin; m["page_answers"] = qwin.page_answers(now, 24, RUNS)      # #2562
        except Exception: pass
        try:
            import waitcp, stats; ev = stats.read_events()      # #2471: tokens burned inside a wait window, per kind (last 24 h)
            m["waiting"] = waitcp.tokens_by_kind(waitcp.tag_records(M.records_with_cloud(now - DAY), ev), now - 86400)
        except Exception: pass
        try:
            import wasted; m["wasted"] = wasted.read(now, RUNS)      # #1756
        except Exception: pass
        text = line(m, now)
        try:
            import usage_roles; rl = usage_roles.line(usage_roles.load(RUNS))      # #2396: 7-day tokens per role with the cache-hit share, numbers only
            if rl: text += " | " + rl
        except Exception: pass
        try:
            import owner_task as OT; d = OT._load(RUNS)      # #2654: daily and weekly sums of the owner workers (the watchdog keeps them), unknown stays unknown
            if d.get("usage_day"): text += " | " + OT.usage_text(d["usage_day"]) + " (today); " + OT.usage_text(d["usage_week"]) + " (7 days)"
        except Exception: pass
        RUNS.mkdir(exist_ok=True)
        with open(RUNS / "usage_report.txt", "a", encoding="utf-8") as f: f.write(text + "\n")
        (RUNS / "usage_report.json").write_text(json.dumps({"at": now}), encoding="utf-8")
        tell(text)
        try: (report or to_private)(f"usage-report-{int(now // DAY)}", text)      # #2493 once per report (the tick runs once a day); a failure never stops the report
        except Exception: pass
        return text
    except Exception: return None

if __name__ == "__main__":
    t = time.time(); print(line(measures(M.jsonl("usage_hist.jsonl", t - DAY), M.records_with_cloud(t - DAY), t, roles=__import__("usage_roles").load(RUNS)), t))
