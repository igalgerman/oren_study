"""#2478 credit cap: the API credit lane (reviews #1460 and jobs #1870) must not burn the month in a few days. Deterministic, no model call.
- #5699 Monthly stop (hard, not part of the rollback): ledger spend since the cycle start + reserved budgets + this run's budget never passes credit_monthly_usd.
Rules (config `[credit_cap]`, rollback: `enabled = false`):
- Daily cap: at most `daily_mult` (1.5) x the linear pace = daily_mult * credit_monthly_usd / days of the cycle (about 5 percent of the month). Spend of the
  local calendar day comes from the lane's ledger (reviews and jobs). A run starts only when spent + the average run cost still fits.
- #2875: with that second limit on, a cap near one run budget stops the lane after a few runs (the hard check below wants room for a FULL budget):
  7 Dec: cap 4.5 USD, budget 3, runs of about 0.4 -> 4 reviews a day. Keep the cap several times max_budget_usd.
- Plan first: while the plan is UNDER its pace (.runs/pace.json level 'behind', fresh) no credit run starts; the review runs on the plan. No fresh pace = no block.
- Nothing to read: a PR whose diff holds no file but the built copies (or no file) is not sent to the credit lane (`nothing_to_read`).
- Repeated errors: `max_fail_streak` (3) failed runs in a row (error / unread / incomplete) pause the lane for `pause_minutes` (120); ONE alarm; a good run resets.
- Alarm: ONE per day when the day's spend reaches `alarm_pct` (80) of the cap. Alarms go to the orchestrator / owner push / Slack / Dot path (alerts.raise_alarm),
  never to GitHub; the text holds no dollar amounts.
State: .runs/credit_cap.json. Run the tests: python3 tools/runner/test_credit_cap.py"""
import atomic_io as AW
import json, os, time
from datetime import date, datetime
from pathlib import Path
import credit_pace as P

DEFAULTS = {"enabled": True, "daily_mult": 1.5, "pace_to_expiry": True, "plan_first": True, "alarm_pct": 80, "max_fail_streak": 3, "pause_minutes": 120}
FAILS = ("error", "unread", "incomplete")
BUILT = ("oren2/index.html", "oren2/cf/public/index.html")   # game-tree-ok: path names only, never read
PACE_MAX_AGE = 15 * 60

def settings(cfg, today=None):
    out = dict(DEFAULTS); out.update((cfg or {}).get("credit_cap") or {})
    n = (cfg or {}).get("credit_cap_normal") or {}      # #2875: the fast spend was ordered for ONE cycle: from this date the normal values are back
    if n.get("from") and (today or date.today()).isoformat() >= str(n["from"]): out.update({k: v for k, v in n.items() if k != "from"})
    return out

def daily_cap(cfg, today=None, runs=None, now=None):
    """USD per day: daily_mult x the linear pace of the current cycle; with runs and `pace_to_expiry`, also x the pace still needed (balance / days left),
    whichever is lower, so the credit lasts to the credit day. pace_to_expiry = false (#2875, owner: finishing early is fine): the linear pace only."""
    s = P.settings(cfg); today = today or date.today(); c = settings(cfg, today)
    start, exp = P.cycle(today, int(s["credit_day"]) or 29)
    lin = float(s["credit_monthly_usd"]) / max(1, (exp - start).days + 1)
    if runs is not None and c["pace_to_expiry"]:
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

def spent_cycle(cfg, runs, now, today=None):
    """#5699 ledger spend since the start of the current credit cycle."""
    start, _ = P.cycle(today or date.fromtimestamp(now), int(P.settings(cfg)["credit_day"]) or 29)
    return sum(c for ts, c in _rows(runs) if ts >= P._ts(start))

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
        AW.write_text(p, json.dumps(st))
    except OSError: pass

def plan_under_pace(pace_state, now):
    st = pace_state or {}
    return st.get("level") == "behind" and now - float(st.get("at", 0)) < PACE_MAX_AGE

RESERVE_TTL = 2 * 3600          # a reservation of a run that died without releasing is dropped after this

def _reserved(st, now): return [x for x in st.get("reserved", []) if isinstance(x, list) and len(x) == 3 and now - float(x[1]) < RESERVE_TTL]

def skip_reason(cfg, runs, now, pace_state=None, today=None, need=None):
    """'' when a credit run may start, else the reason it must not (the caller runs the review on the plan / starts no job).
    HARD cap: today's spend + the budgets reserved by runs already started + this run's full budget `need` (default max_budget_usd) must fit the cap."""
    c = settings(cfg); s = P.settings(cfg)
    need = float(s["max_budget_usd"]) if need is None else float(need)
    held = sum(float(x[2]) for x in _reserved(_state(runs), now))
    if spent_cycle(cfg, runs, now, today) + held + need > float(s["credit_monthly_usd"]): return "approved monthly amount reached"
    if not c["enabled"]: return ""
    if c["plan_first"] and plan_under_pace(pace_state, now): return "plan is under its pace: plan first"
    if now < float(_state(runs).get("pause_until", 0)): return "paused after repeated errors"
    cap = daily_cap(cfg, today, runs, now)
    if spent_today(runs, now) + held + need > cap: return "daily credit cap reached"
    return ""

class _Lock:
    """Short exclusive file lock around check + reserve, so runs that start together see each other's reservation."""
    def __init__(self, runs): self.p = Path(runs) / "credit_cap.lock"
    def __enter__(self):
        self.p.parent.mkdir(parents=True, exist_ok=True)
        if not self._take():
            with __import__("ghcache").waiting(f"lock {self.p.stem}"):   # #5638
                for _ in range(100):
                    time.sleep(0.05)
                    if self._take(): break
        return self
    def _take(self):
        try: os.close(os.open(self.p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)); return True
        except FileExistsError:
            try:
                if time.time() - self.p.stat().st_mtime > 30: self.p.unlink()          # a dead holder
            except OSError: pass
            return False
    def __exit__(self, *a):
        try: self.p.unlink()
        except OSError: pass

def reserve(cfg, runs, now, pace_state=None, today=None, need=None):
    """-> (reason, token). Reason '' = the run may start and its full budget is now reserved (call release(token) after its ledger row is written)."""
    with _Lock(runs):
        why = skip_reason(cfg, runs, now, pace_state, today, need)
        if why: __import__("hygiene_flags").acted("credit_cap.enabled", runs=runs, key=f"{why}-{int(now // 86400)}"); return why, None
        need = float(P.settings(cfg)["max_budget_usd"]) if need is None else float(need)
        tok = f"{os.getpid()}-{time.time_ns()}"; st = _state(runs)
        st["reserved"] = _reserved(st, now) + [[tok, now, need]]; _save(runs, st)
        return "", tok

def release(runs, token):
    if not token: return
    with _Lock(runs):
        st = _state(runs); st["reserved"] = [x for x in st.get("reserved", []) if not (isinstance(x, list) and x and x[0] == token)]; _save(runs, st)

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

def replay(runs, cfg=None, since=None):
    """Read-only check of a real ledger: -> (days, max day as percent of the linear pace, ok). Percent only, no dollar amounts. ok = no day above daily_mult x 100 percent."""
    c = settings(cfg); s = P.settings(cfg); per = {}
    for ts, cost in _rows(runs):
        d = date.fromtimestamp(ts)
        if since and d < since: continue
        per[d] = per.get(d, 0.0) + cost
    worst = 0.0
    for d, cost in per.items():
        start, exp = P.cycle(d, int(s["credit_day"]) or 29)
        lin = float(s["credit_monthly_usd"]) / max(1, (exp - start).days + 1)
        worst = max(worst, cost / lin * 100)
    return len(per), worst, worst <= float(c["daily_mult"]) * 100 + 1e-6

if __name__ == "__main__":      # python3 tools/runner/credit_cap.py --replay <runs dir> [YYYY-MM-DD]   (read only; run where the real ledger is)
    import sys
    if len(sys.argv) >= 3 and sys.argv[1] == "--replay":
        import localcfg
        n, w, ok = replay(sys.argv[2], localcfg.load(Path(__file__).resolve().parent), date.fromisoformat(sys.argv[3]) if len(sys.argv) > 3 else None)
        print(f"replay: {n} days, worst day {w:.0f} percent of the linear pace (limit {settings({})['daily_mult'] * 100:.0f}): {'PASS' if ok else 'FAIL'}")
        sys.exit(0 if ok else 1)
    print(__doc__)
