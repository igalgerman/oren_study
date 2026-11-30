"""#1333 (step 1 of #1332): ONE daily usage line, report only (no lane, freeze or model decision reads it). Runs from the watchdog's
usage_tick, so it also runs while the runner is frozen. The five measures (a missing source = 'unknown', never 0):
  1. week points used in the last 24 h against DAILY_BUDGET (14)   (usage_hist `week`, the dashboard's source)
  2. points per busy agent-hour                                    (usage_hist `busy` x time between samples)
  3. share of the control sessions in the recorded tokens          (usage_sessions.jsonl)
  4. size of the start-up prompt (mean `context` at SessionStart)
  5. local (non-cloud) tokens per 1 point
Output: .runs/usage_report.txt (one line appended per day) + the line to the orchestrator. Off: config `usage_report = false`."""
import json, os, time, tomllib
from pathlib import Path
import usage_monitor as M
import pace   # #1337: the daily target lives in pace.py + config usage_pace_daily only

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
def _cfg():
    try: return tomllib.loads((HERE / "config.toml").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}

DAY, DAILY_BUDGET = 86400, pace.daily(_cfg())   # the same value the governor's pace uses (config usage_pace_daily, default pace.DEFAULT_DAILY)
CONTROL = ("orchestrator", "inbox", "inspector", "executor")

def measures(hist, sess, now):
    """pure: usage_hist samples + usage_sessions records -> the five numbers (None = unknown)."""
    pts = M.week_burn(hist, now, DAY)
    rows = sorted((h for h in hist if now - DAY <= h.get("at", 0) <= now), key=lambda h: h["at"])
    hours = sum((b["at"] - a["at"]) / 3600 * (a.get("busy") or 0) for a, b in zip(rows, rows[1:]))
    day = [r for r in sess if r.get("ts", 0) >= now - DAY]
    by = M.session_tokens(day)
    total = sum(t for _, t in by.values())
    ctx = [r["context"] for r in day if r.get("event") == "SessionStart" and (r.get("context") or 0) > 0]
    origin = {}
    for r in day: origin[r.get("session") or "?"] = r.get("origin") or origin.get(r.get("session") or "?", "")
    local = sum(t for s, (_, t) in by.items() if origin.get(s) == "local")
    return {"week_pts": pts,
            "pts_per_busy_h": pts / hours if pts is not None and hours > 0 else None,
            "control_share": 100.0 * sum(t for r, t in by.values() if r in CONTROL) / total if total else None,
            "prompt_size": sum(ctx) / len(ctx) if ctx else None,
            "local_per_pt": local / pts if pts and pts > 0 and total else None}

def line(m, now):
    f = lambda k, fmt: "unknown" if m.get(k) is None else fmt(m[k])
    return (f"USAGE {time.strftime('%Y-%m-%d', time.localtime(now))}: week points today " + f("week_pts", lambda v: f"{v:.1f}/{DAILY_BUDGET:g}")
            + " | per busy agent-hour " + f("pts_per_busy_h", lambda v: f"{v:.2f}")
            + " | control share " + f("control_share", lambda v: f"{v:.0f}%")
            + " | start-up prompt " + f("prompt_size", lambda v: f"{v / 1000:.0f}k")
            + " | local tokens per point " + f("local_per_pt", lambda v: f"{v:.0f}"))

def tick(tell=print, now=None, enabled=True):
    """Watchdog hook: at most once a day. -> the line, or None (off, not due, or any error: never raises, changes nothing else)."""
    if not enabled: return None
    now = now or time.time()
    try:
        st = json.loads((RUNS / "usage_report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): st = {}
    try:
        if now - st.get("at", 0) < DAY: return None
        text = line(measures(M.jsonl("usage_hist.jsonl", now - DAY), M.jsonl("usage_sessions.jsonl", now - DAY), now), now)
        RUNS.mkdir(exist_ok=True)
        with open(RUNS / "usage_report.txt", "a", encoding="utf-8") as f: f.write(text + "\n")
        (RUNS / "usage_report.json").write_text(json.dumps({"at": now}), encoding="utf-8")
        tell(text)
        return text
    except Exception: return None

if __name__ == "__main__":
    t = time.time(); print(line(measures(M.jsonl("usage_hist.jsonl", t - DAY), M.jsonl("usage_sessions.jsonl", t - DAY), t), t))
