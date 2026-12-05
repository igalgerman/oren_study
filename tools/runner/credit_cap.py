"""#2478 credit cap: the API credit lane (reviews #1460 and jobs #1870) must not burn the month in a few days. Deterministic, no model call.
Rules (config `[credit_cap]`, rollback: `enabled = false`):
- Daily cap: at most `daily_mult` (1.5) x the linear pace = daily_mult * credit_monthly_usd / days of the cycle (about 5 percent of the month). Spend of the
  local calendar day comes from the lane's ledger (reviews and jobs). A run starts only when spent + the average run cost still fits.
- Plan first: while the plan is UNDER its pace (.runs/pace.json level 'behind', fresh) no credit run starts; the review runs on the plan. No fresh pace = no block.
- Nothing to read: a PR whose diff holds no file but the built copies (or no file) is not sent to the credit lane (`nothing_to_read`).
- Repeated errors: `max_fail_streak` (3) failed runs in a row (error / unread / incomplete) pause the lane for `pause_minutes` (120); ONE alarm; a good run resets.
- Alarm: ONE per day when the day's spend reaches `alarm_pct` (80) of the cap. Alarms go to the orchestrator / owner push / Slack / Dot path (alerts.raise_alarm),
  never to GitHub; the text holds no dollar amounts.
State: .runs/credit_cap.json. Run the tests: python3 tools/runner/test_credit_cap.py"""
import json, os, time
from datetime import date, datetime
from pathlib import Path
import credit_pace as P

DEFAULTS = {"enabled": True, "daily_mult": 1.5, "plan_first": True, "alarm_pct": 80, "max_fail_streak": 3, "pause_minutes": 120}
FAILS = ("error", "unread", "incomplete")
BUILT = ("oren2/index.html", "oren2/cf/public/index.html")   # game-tree-ok: path names only, never read
PACE_MAX_AGE = 15 * 60

def settings(cfg):
    out = dict(DEFAULTS); out.update((cfg or {}).get("credit_cap") or {}); return out

def daily_cap(cfg, today=None, runs=None, now=None):
    """USD per day: daily_mult x the linear pace of the current cycle; with runs, also x the pace still needed (balance / days left), whichever is lower,
    so a lane that spent at the cap on earlier days gets a smaller cap and the credit lasts to the credit day."""
    s = P.settings(cfg); c = settings(cfg); today = today or date.today()
    start, exp = P.cycle(today, int(s["credit_day"]) or 29)
    lin = float(s["credit_monthly_usd"]) / max(1, (exp - start).days + 1)
    if runs is not None:
        try:
            i = P.compute(cfg, runs, now if now is not None else time.time(), today)
            if i["status"] not in ("unknown", "expired"): lin = min(lin, i["need_per_day"])
        except Exception: pass
    return float(c["daily_mult"]) * lin

def _rows(runs):
    out = []
    try: lines = (Path(runs) / "credit_review_ledger.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError: return out
    for l in lines:
        try: r = json.loads(l)
        except ValueError: continue
        if isinstance(r, dict) and isinstance(r.get("ts"), (int, float)): out.append((float(r["ts"]), float(r.get("cost_usd") or 0)))
    return out

def spent_today(runs, now):
    d0 = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    return sum(c for ts, c in _rows(runs) if ts >= d0)

def avg_cost(runs, cfg):
    mx = float(P.settings(cfg)["max_budget_usd"]); paid = [min(c, mx) for _, c in _rows(runs) if c > 0][-20:]       # a run never costs more than its budget
    return sum(paid) / len(paid) if paid else mx / 2

def _state(runs):
    try: d = json.loads((Path(runs) / "credit_cap.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return d if isinstance(d, dict) else {}

def _save(runs, st):
    try:
        p = Path(runs) / "credit_cap.json"; p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(st), encoding="utf-8"); os.replace(tmp, p)
    except OSError: pass

def plan_under_pace(pace_state, now):
    st = pace_state or {}
    return st.get("level") == "behind" and now - float(st.get("at", 0)) < PACE_MAX_AGE

def skip_reason(cfg, runs, now, pace_state=None, today=None):
    """'' when a credit run may start, else the reason it must not (the caller runs the review on the plan / starts no job)."""
    c = settings(cfg)
    if not c["enabled"]: return ""
    if c["plan_first"] and plan_under_pace(pace_state, now): return "plan is under its pace: plan first"
    if now < float(_state(runs).get("pause_until", 0)): return "paused after repeated errors"
    cap = daily_cap(cfg, today, runs, now)
    if spent_today(runs, now) + avg_cost(runs, cfg) > cap: return "daily credit cap reached"
    return ""

def nothing_to_read(files):
    """files = the PR's changed paths (None = unknown -> False). True when none is left after the built copies."""
    if files is None: return False
    return not [f for f in files if f and f not in BUILT]

def note_run(status, runs, now, cfg, alert=None):
    """One finished run: failures in a row pause the lane (ONE alarm), a good run resets the count."""
    c = settings(cfg)
    if not c["enabled"] or status not in FAILS + ("ok",): return
    st = _state(runs)
    if status == "ok": st["fails"] = 0
    else:
        st["fails"] = int(st.get("fails", 0)) + 1
        if st["fails"] >= int(c["max_fail_streak"]) and now >= float(st.get("pause_until", 0)):
            st["pause_until"] = now + float(c["pause_minutes"]) * 60; st["fails"] = 0
            if alert:
                try: alert(f"CREDIT LANE paused {int(c['pause_minutes'])} min after {int(c['max_fail_streak'])} failed runs in a row (errors or unread). Check .runs/credit_errors.log.")
                except Exception: pass
    _save(runs, st)

def check_alarm(cfg, runs, now, alert, today=None):
    """ONE alarm per day at alarm_pct of the daily cap. No dollar amounts in the text."""
    c = settings(cfg)
    if not c["enabled"] or not alert: return
    cap = daily_cap(cfg, today, runs, now)
    if cap <= 0 or spent_today(runs, now) < cap * float(c["alarm_pct"]) / 100: return
    st = _state(runs); day = time.strftime("%Y-%m-%d", time.localtime(now))
    if st.get("alarm_day") == day: return
    st["alarm_day"] = day; _save(runs, st)
    try: alert(f"CREDIT LANE: today's credit use reached {int(c['alarm_pct'])} percent of the daily cap. No more credit runs start once the cap is reached; reviews run on the plan.")
    except Exception: pass
