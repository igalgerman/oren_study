"""#1868 API credit pace (deterministic, no model call): how much must be spent per day so the credit is used before it is replaced, vs the real spend of
the last 24 h. The governor (runner.credit_step) calls tick() each pass: behind -> one more parallel credit review lane per pass up to
credit_lanes_max (the plan lane count is untouched, #1465); not behind -> one lane fewer per pass, back to 1. ONE line a day to the orchestrator when behind,
ONE alarm 3 days before expiry with more than 20 percent unspent. Never touches max_budget_usd (per run) or autoreload_off_confirmed.
Config [credit_review]: credit_day (29: the credit of a month ends on that day, the next cycle starts the day after with the full credit_monthly_usd (200);
no date or amount to edit each month), credit_grant_usd + credit_grant_date (optional, FIRST cycle only: the real grant when it is not the full amount; ignored
once that cycle is over), credit_lanes_max (3), credit_lanes_min (1; #2875: lanes kept open even when the spend is ahead), console_balance_usd (optional owner note from the console, compared with our own balance). credit_day = 0 with
credit_expires = a date: one fixed credit that expires on that date (then "expired").
#2005 console note (the owner's console numbers, three keys): console_balance_usd (credits left), console_month_spend_usd (spend this month of the limit credit_monthly_usd)
and console_note_date (the day he read them). With the date inside the current cycle the balance is the cap min(credits left, limit - month spend) minus the ledger spend
after the note date (never a stale number: an older cycle's note is ignored); without it the balance is the cycle's credit minus the ledger.
Balance = the cycle's credit - the ledger's cost_usd since the cycle start (the lane's own spend log: .runs/credit_review_ledger.jsonl). State: .runs/credit_pace.json
(lanes, floor, the cycle start and the last cycle's spend).
"""
import atomic_io as AW
import calendar, json, math, os, re
from datetime import date, datetime, timedelta
from pathlib import Path

DAY = 86400
DEFAULTS = {"credit_grant_usd": 0.0, "credit_grant_date": "", "credit_expires": "", "credit_day": 29, "credit_monthly_usd": 200.0, "credit_lanes_max": 3, "credit_lanes_min": 1, "console_balance_usd": 0.0,
            "console_month_spend_usd": 0.0, "console_note_date": "", "max_budget_usd": 3.0}

def settings(cfg, today=None):
    """#2897: the raised lane floor (credit_lanes_min) is a time limited rule of this credit period: from [credit_cap_normal] from (the renewal day) its normal value is back by itself."""
    out = dict(DEFAULTS); out.update((cfg or {}).get("credit_review") or {})
    n = (cfg or {}).get("credit_cap_normal") or {}
    if n.get("from") and "credit_lanes_min" in n and (today or date.today()).isoformat() >= str(n["from"]): out["credit_lanes_min"] = n["credit_lanes_min"]
    return out

def _on(y, m, day): return date(y, m, min(day, calendar.monthrange(y, m)[1]))      # day clamped to the month length (30/31 in a short month)

def next_expiry(today, day):
    """The next `day` of a month on or after today (clamped to the month length)."""
    d = _on(today.year, today.month, day)
    if d >= today: return d
    return _on(today.year + (today.month == 12), today.month % 12 + 1, day)

def cycle(today, day):
    """-> (start, expiry): the credit of this cycle ends on `expiry` (the next credit day); the cycle started the day after the credit day before it."""
    exp = next_expiry(today, day)
    prev = _on(exp.year - (exp.month == 1), (exp.month - 2) % 12 + 1, day)
    return prev + timedelta(days=1), exp

def _ts(d): return datetime.combine(d, datetime.min.time()).timestamp()

def _amount(s, start, exp):
    """-> (credit of the cycle, the date its spend counts from): the first-cycle override when its grant date lies in this cycle, else the full monthly credit."""
    try: gd = date.fromisoformat(str(s["credit_grant_date"]))
    except ValueError: gd = None
    if gd and float(s["credit_grant_usd"]) > 0 and start <= gd <= exp: return float(s["credit_grant_usd"]), gd
    return float(s["credit_monthly_usd"]), start

def _console(s, start, exp):
    """-> (cap, note date) from the owner's console note, or (None, None): a note counts only with a date inside this cycle and a positive balance or month spend."""
    try: nd = date.fromisoformat(str(s["console_note_date"]))
    except ValueError: return None, None
    bal, spent = float(s["console_balance_usd"]), float(s["console_month_spend_usd"])
    if not (start <= nd <= exp) or (bal <= 0 and spent <= 0): return None, None
    caps = ([bal] if bal > 0 else []) + ([max(0.0, float(s["credit_monthly_usd"]) - spent)] if spent > 0 else [])
    return min(caps), nd

def _rows(runs):
    out = []
    try: lines = (Path(runs) / "credit_review_ledger.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError: return out
    for l in lines:
        try: r = json.loads(l)
        except ValueError: continue
        if isinstance(r, dict) and isinstance(r.get("ts"), (int, float)): out.append((r["ts"], float(r.get("cost_usd") or 0)))
    return out

def _outage_end(runs, now):
    """#2053: ts of the last run in the last 24 h that failed on the usage limit (status credit, or an error whose note names the limit), else None.
    Such a day is no judgement of the lane's own rate, so the stall alarm waits until 24 h after it."""
    last = None
    try: lines = (Path(runs) / "credit_review_ledger.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError: return None
    for l in lines:
        try: r = json.loads(l)
        except ValueError: continue
        if not (isinstance(r, dict) and isinstance(r.get("ts"), (int, float)) and r["ts"] >= now - DAY): continue
        if r.get("status") == "credit" or (r.get("status") == "error" and re.search(r"usage limit|limit reached", str(r.get("note") or ""), re.I)): last = max(last or 0, r["ts"])
    return last

def _state(runs):
    try: d = json.loads((Path(runs) / "credit_pace.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return d if isinstance(d, dict) else {}

def _save(runs, st):
    try:
        p = Path(runs) / "credit_pace.json"; p.parent.mkdir(parents=True, exist_ok=True)
        AW.write_text(p, json.dumps(st))
    except OSError: pass

def compute(cfg, runs, now, today=None):
    """-> dict(status, line, balance, need_per_day, spent_24h, days_left, grant, avg_cost, expires, start). status: unknown|expired|behind|on pace|ahead."""
    s = settings(cfg); today = today or date.today(); day = int(s["credit_day"])
    rows = _rows(runs); spent24 = sum(c for ts, c in rows if ts >= now - DAY)
    paid = [c for _, c in rows if c > 0]; avg = sum(paid) / len(paid) if paid else float(s["max_budget_usd"]) / 2
    info = {"balance": 0.0, "grant": 0.0, "spent_24h": spent24, "avg_cost": avg, "need_per_day": 0.0, "days_left": None, "expires": None, "start": None, "from_console": False}
    if day > 0: start, exp = cycle(today, day); grant, since = _amount(s, start, exp)
    else:                                                         # one fixed credit
        try: exp = date.fromisoformat(str(s["credit_expires"]).strip()); start = date.fromisoformat(str(s["credit_grant_date"]))
        except ValueError: return {**info, "status": "unknown", "line": "Credit pace: unknown (credit_day, or credit_expires and credit_grant_date, not set)"}
        grant, since = float(s["credit_grant_usd"]), start
        if exp < today: return {**info, "status": "expired", "expires": exp, "line": "Credit pace: expired"}
    if grant <= 0: return {**info, "status": "unknown", "line": "Credit pace: unknown (no credit amount set)"}
    cap, nd = _console(s, start, exp) if day > 0 else (None, None)
    if cap is not None: grant, bal = float(s["credit_monthly_usd"]), max(0.0, cap - sum(c for ts, c in rows if ts >= _ts(nd)))
    else: bal = max(0.0, grant - sum(c for ts, c in rows if ts >= _ts(since)))
    info["from_console"] = cap is not None
    days = max(1, (exp - today).days); need = bal / days
    info.update(balance=bal, grant=grant, need_per_day=need, days_left=days, expires=exp, start=start)
    if spent24 < need * 0.9: st, t = "behind", f"behind by {need - spent24:.2f} USD per day"
    elif spent24 > need * 1.1: st, t = "ahead", f"ahead (spends {spent24 - need:.2f} USD per day more than needed)"
    else: st, t = "on pace", "on pace"
    return {**info, "status": st, "line": f"Credit pace: {t}: need {need:.2f} USD/day ({bal:.2f} USD left{' by the limit headroom' if cap is not None else ''}, {days} days to {exp}), spent {spent24:.2f} USD in 24 h"}

def _rollover(s, st, info, rows, today):
    """The cycle changed since the state was written: store the spend of the cycle that ended ('last_cycle') and the lane floor of the new one
    (2 when less than 80 percent was used, else 1). First run (no stored cycle): nothing to judge."""
    new = str(info["start"]); old = st.get("cycle_start")
    if old and old != new:
        spent = sum(c for ts, c in rows if _ts(date.fromisoformat(old)) <= ts < _ts(info["start"])); amt = float(st.get("cycle_amount") or 0)
        pct = spent / amt * 100 if amt > 0 else 100.0
        st["last_cycle"] = {"spent": round(spent, 2), "amount": round(amt, 2), "pct": round(pct), "rolled": str(today)}
        st["floor"] = 2 if pct < 80 else 1
    st["cycle_start"] = new; st["cycle_amount"] = info["grant"]; st.setdefault("floor", 1)

def low_use_cause(cfg, runs, now, today, prs_waiting):
    """#3968 the likely cause of a quiet credit lane, with the action: lane paused / plan first / daily cap / no work to review. No amounts."""
    import credit_review as CR, credit_cap as CC
    try:
        if CR.limit_active(cfg, now, runs) or CR.stop_open(runs):
            return "the lane is paused or stopped (usage limit, key or credit stop)", "check .runs/credit_review.json and the stop alarm; reviews run on the plan meanwhile"
    except Exception: pass
    c = CC.settings(cfg, today)
    if c.get("enabled") and c.get("plan_first"):
        return "plan first: credit runs wait while the plan is under its pace", "set plan_first = false in [credit_cap_normal] of tools/runner/config.toml (an owner answer, #3968)"
    if prs_waiting is not None and prs_waiting <= 0:
        return "no work: no PRs are waiting for review and no credit job is due", "file small background jobs for the credit lane, or accept the unused credit"
    if c.get("enabled"):
        return "daily cap: the cap leaves no room to make up quiet days", "raise daily_mult in [credit_cap] / [credit_cap_normal] (an owner answer: it is a paid limit)"
    return "unknown: no cap, no pause and PRs are waiting", "check .runs/credit_errors.log and that the lane runs"

def tick(cfg, runs, now, today=None, send=None, prs_waiting=None, alarm=None):
    """One governor pass -> compute() + {'lanes': n}. Lane count: +1 per pass while behind (cap credit_lanes_max), -1 per pass otherwise (min 1).
    Alerts (via send, to the orchestrator, never the owner): one per day when behind; one when 3 days (or less) to expiry with >20% unspent."""
    today = today or date.today(); s = settings(cfg, today); send = send or (lambda t: None)
    info = compute(cfg, runs, now, today); st = _state(runs)
    cap = max(1, int(s["credit_lanes_max"]))
    if info["start"]: _rollover(s, st, info, _rows(runs), today)
    floor = max(1, min(cap, max(int(st.get("floor", 1)), int(s["credit_lanes_min"])))); lanes = max(floor, min(cap, int(st.get("lanes", 1))))
    lanes = min(cap, lanes + 1) if info["status"] == "behind" else max(floor, lanes - 1)
    day = str(today); extra = 0
    if info["status"] == "behind":
        extra = max(1, math.ceil((info["need_per_day"] - info["spent_24h"]) / max(info["avg_cost"], 0.01)))
        if st.get("behind_day") != day:
            st["behind_day"] = day
            msg = f"{info['line']}. About {extra} extra reviews a day would use it up (the credit lane now runs {lanes} in parallel, cap {cap})."
            if info["spent_24h"] < 0.7 * info["need_per_day"] and _outage_end(runs, now) is None and not ((cfg or {}).get('credit_cap') or {}).get('enabled', False):      # #2053: not on an outage day; #2478 the cap holds the lane back on purpose, so no stall text while it is on; #2053 / #2021 stall alarm: in the same daily line (behind always holds when spend is under 70 percent)
                msg += (f" Credit stall: spend is under 70 percent of the pace. Check .runs/credit_errors.log, the usage limit and the key: the lane or its jobs may not be running.")
            if prs_waiting is not None and prs_waiting < extra: msg += f" not enough PRs to review ({prs_waiting} waiting): the lane cannot use it all; consider read-only Opus work (a proposal only)."
            try: fresh = info["start"] <= date.fromisoformat(str(s["console_note_date"])) <= info["expires"]        # #3968: a note of an older period is not compared
            except ValueError: fresh = not str(s["console_note_date"]).strip()                                                 # no date at all: the old way
            diff = abs(info["balance"] - float(s["console_balance_usd"])) if float(s["console_balance_usd"]) > 0 and not info["from_console"] and fresh else 0
            if diff > 5: msg += f" Our balance differs from the owner's console note by {diff:.2f} USD (more than 5)."
            send(msg)
    # #3968: under half of two days of the needed pace at ANY point of the period: ONE alarm per period + cause (not only 3 days before expiry)
    if info["start"] and info["need_per_day"] > 0 and st.get("low_use_cycle") != str(info["start"]) and sum(c for ts, c in _rows(runs) if ts >= now - 2 * DAY) < info["need_per_day"]:
        why, act = low_use_cause(cfg, runs, now, today, prs_waiting)
        try:
            import alerts; alarm = alarm or alerts.raise_alarm
            alarm("CREDIT-LOW", str(info["start"]), f"API credit lane: the credit is used far slower than needed for 2 days. Cause: {why}. Action: {act}.", now=now, every=1440)
            st["low_use_cycle"] = str(info["start"])
        except Exception: pass
    if info["expires"] and 0 < (info["expires"] - today).days <= 3 and info["grant"] > 0 and info["balance"] > 0.2 * info["grant"] and st.get("expiry_alarm") != str(info["expires"]):
        st["expiry_alarm"] = str(info["expires"]); n = max(1, math.ceil(info["balance"] / max(info["avg_cost"], 0.01)))
        send(f"Credit expires in {(info['expires'] - today).days} days with {info['balance']:.2f} USD ({info['balance'] / info['grant'] * 100:.0f}%) unspent: about {n} reviews would use it up.")
    st["lanes"] = lanes; _save(runs, st)
    return {**info, "lanes": lanes, "extra_reviews": extra}

def lanes(runs, cfg=None):
    """How many credit review lanes the governor allows now (1 when no state)."""
    cap = max(1, int(settings(cfg)["credit_lanes_max"]))
    try: return max(1, min(cap, int(_state(runs).get("lanes", 1))))
    except (TypeError, ValueError): return 1

def night_line(cfg, runs, now, today=None):
    """The daily report line; on the day a cycle rolled over it also says how much of the last cycle was used."""
    try:
        today = today or date.today(); i = compute(cfg, runs, now, today); out = i["line"] + f" (credit lanes now {lanes(runs, cfg)})"
        lc = _state(runs).get("last_cycle")
        if lc and lc.get("rolled") == str(today): out += f"; last cycle: spent {lc['spent']:.2f} of {lc['amount']:.2f} USD ({lc['pct']} percent used)"
        return out
    except Exception as e: return f"Credit pace: unavailable ({e!r})"
