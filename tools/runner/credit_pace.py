"""#1868 API credit pace (deterministic, no model call): how much must be spent per day so the credit is used before it is replaced, vs the real spend of
the last 24 h. The governor (runner.credit_step) calls tick() each pass: behind -> one more parallel credit review lane per pass up to
credit_lanes_max (the plan lane count is untouched, #1465); not behind -> one lane fewer per pass, back to 1. ONE line a day to the orchestrator when behind,
ONE alarm 3 days before expiry with more than 20 percent unspent. Never touches max_budget_usd (per run) or autoreload_off_confirmed.
Config [credit_review]: credit_grant_usd (the most recent credit), credit_grant_date, credit_expires ("" = unknown; else a date, moved by itself to the next
credit_day (29) once past), credit_lanes_max (3), console_balance_usd (optional owner note from the console, compared with our own balance).
Balance = grant - the ledger's cost_usd since the grant date (the lane's own spend log: .runs/credit_review_ledger.jsonl). State: .runs/credit_pace.json."""
import json, math, os
from datetime import date, datetime, timedelta
from pathlib import Path

DAY = 86400
DEFAULTS = {"credit_grant_usd": 0.0, "credit_grant_date": "", "credit_expires": "", "credit_day": 29, "credit_lanes_max": 3, "console_balance_usd": 0.0,
            "max_budget_usd": 3.0}

def settings(cfg):
    out = dict(DEFAULTS); out.update((cfg or {}).get("credit_review") or {}); return out

def next_expiry(today, day):
    """The next `day` of a month on or after today."""
    d = date(today.year, today.month, min(day, 28) if day > 28 and today.month == 2 else day)
    if d >= today: return d
    y, m = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
    return date(y, m, min(day, 28) if day > 28 and m == 2 else day)

def _rows(runs):
    out = []
    try: lines = (Path(runs) / "credit_review_ledger.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError: return out
    for l in lines:
        try: r = json.loads(l)
        except ValueError: continue
        if isinstance(r, dict) and isinstance(r.get("ts"), (int, float)): out.append((r["ts"], float(r.get("cost_usd") or 0)))
    return out

def _state(runs):
    try: d = json.loads((Path(runs) / "credit_pace.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return d if isinstance(d, dict) else {}

def _save(runs, st):
    try:
        p = Path(runs) / "credit_pace.json"; p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(st), encoding="utf-8"); os.replace(tmp, p)
    except OSError: pass

def compute(cfg, runs, now, today=None):
    """-> dict(status, line, balance, need_per_day, spent_24h, days_left, grant, avg_cost, expires). status: unknown|expired|behind|on pace|ahead."""
    s = settings(cfg); today = today or date.today()
    rows = _rows(runs); since = 0.0
    try: since = datetime.combine(date.fromisoformat(str(s["credit_grant_date"])), datetime.min.time()).timestamp()
    except ValueError: pass
    grant = float(s["credit_grant_usd"]); spent_total = sum(c for ts, c in rows if ts >= since)
    spent24 = sum(c for ts, c in rows if ts >= now - DAY)
    paid = [c for _, c in rows if c > 0]; avg = sum(paid) / len(paid) if paid else float(s["max_budget_usd"]) / 2
    bal = max(0.0, grant - spent_total)
    info = {"balance": bal, "grant": grant, "spent_24h": spent24, "avg_cost": avg, "need_per_day": 0.0, "days_left": None, "expires": None}
    exp_s = str(s["credit_expires"]).strip()
    if not exp_s or grant <= 0: return {**info, "status": "unknown", "line": "Credit pace: unknown (credit_expires or credit_grant_usd not set)"}
    try: exp = date.fromisoformat(exp_s)
    except ValueError: return {**info, "status": "unknown", "line": "Credit pace: unknown (credit_expires is not a date)"}
    if exp < today and int(s["credit_day"]) > 0: exp = next_expiry(today, int(s["credit_day"]))     # moves by itself to the next grant day
    elif exp < today: return {**info, "status": "expired", "expires": exp, "line": "Credit pace: expired"}
    days = max(1, (exp - today).days); need = bal / days
    info.update(need_per_day=need, days_left=days, expires=exp)
    if today > exp: return {**info, "status": "expired", "line": "Credit pace: expired"}
    if spent24 < need * 0.9: st, t = "behind", f"behind by {need - spent24:.2f} USD per day"
    elif spent24 > need * 1.1: st, t = "ahead", f"ahead (spends {spent24 - need:.2f} USD per day more than needed)"
    else: st, t = "on pace", "on pace"
    return {**info, "status": st, "line": f"Credit pace: {t}: need {need:.2f} USD/day ({bal:.2f} USD left, {days} days to {exp}), spent {spent24:.2f} USD in 24 h"}

def tick(cfg, runs, now, today=None, send=None, prs_waiting=None):
    """One governor pass -> compute() + {'lanes': n}. Lane count: +1 per pass while behind (cap credit_lanes_max), -1 per pass otherwise (min 1).
    Alerts (via send, to the orchestrator, never the owner): one per day when behind; one when 3 days (or less) to expiry with >20% unspent."""
    s = settings(cfg); today = today or date.today(); send = send or (lambda t: None)
    info = compute(cfg, runs, now, today); st = _state(runs)
    cap = max(1, int(s["credit_lanes_max"])); lanes = max(1, min(cap, int(st.get("lanes", 1))))
    lanes = min(cap, lanes + 1) if info["status"] == "behind" else max(1, lanes - 1)
    day = str(today); extra = 0
    if info["status"] == "behind":
        extra = max(1, math.ceil((info["need_per_day"] - info["spent_24h"]) / max(info["avg_cost"], 0.01)))
        if st.get("behind_day") != day:
            st["behind_day"] = day
            msg = f"{info['line']}. About {extra} extra reviews a day would use it up (the credit lane now runs {lanes} in parallel, cap {cap})."
            if prs_waiting is not None and prs_waiting < extra: msg += f" not enough PRs to review ({prs_waiting} waiting): the lane cannot use it all; consider read-only Opus work (a proposal only)."
            diff = abs(info["balance"] - float(s["console_balance_usd"])) if float(s["console_balance_usd"]) > 0 else 0
            if diff > 5: msg += f" Our balance differs from the owner's console note by {diff:.2f} USD (more than 5)."
            send(msg)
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
    """The daily report line."""
    try: i = compute(cfg, runs, now, today); return i["line"] + f" (credit lanes now {lanes(runs, cfg)})"
    except Exception as e: return f"Credit pace: unavailable ({e!r})"
