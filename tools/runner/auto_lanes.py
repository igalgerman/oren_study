"""#2412 v1: the lane count is AUTOMATIC and week-only. Nobody sets it (no owner, inspector or orchestrator override).
Soft daily limit (uniform use over the week), all from the week meter, the hours left and the target:
  day            = the pace day containing now (pace.day_bounds: starts at the weekly reset's time of day)
  W0             = week % at the start of today (last sample at or before the day start; none -> the oldest sample of today; none at all -> now)
  limit          = clamp((TARGET - W0) / days left including today, BAND_LO, BAND_HI), never more than TARGET - W0    (owner: 16-18 % of the week per day, TARGET 99)
  used_today     = week_pct - W0
  today's room   = limit - used_today ; room <= 0 -> the floor (a burst day is slowed, never stopped hard)
  rate per hour  = room / hours left in the day ; lanes = round((rate - control) / cost), cost = measured %/h per busy agent (prior PRIOR_COST)
  bounds         = [core N_lo (floor, 1 while work is ready), min(core N_hi, ceiling)], at most `step` lanes change per pass.
A day under the limit catches up inside the band (the limit never exceeds BAND_HI). Pure functions, no IO, never raise."""
import pace, lane_cost

TARGET = 99.0           # owner target: the week ends at about 99 %
BAND_LO, BAND_HI = 16.0, 18.0   # soft daily limit, points of the week per day (owner 5 Dec)
RESERVE_DEFAULT = 3.0   # #2437: end-of-week reserve, points of the week kept free (config auto_week_reserve); the plan aims at goal - reserve
PRIOR_COST = 0.20       # %/h per busy agent until a cost is measured
DAY = 86400
MIN_LIMIT = 1.0         # #2571: the day limit is never 0.0 (week at the target at day start): the floor lane still starts work

def week_at_day_start(hist, day_start, week_pct, now):
    """pure: the week % when today started (see module doc). A week meter that dropped inside today (reset) does not occur: today starts at or after the week start."""
    rows = sorted((h for h in hist or [] if isinstance(h, dict) and isinstance(h.get("at"), (int, float)) and isinstance(h.get("week"), (int, float))
                   and h["at"] <= now), key=lambda h: h["at"])
    before = [h for h in rows if h["at"] <= day_start]
    if before: return float(before[-1]["week"])
    today = [h for h in rows if h["at"] > day_start]
    if today: return float(today[0]["week"])
    return float(week_pct)

def soft_limit(w0, week_reset, day_start, target=TARGET):
    """pure: today's soft limit, points of the week: what is left to the target spread over the days left (today included), inside the band; at least MIN_LIMIT (#2571), so it may pass the target by that little."""
    days_left = max(1.0, (week_reset - day_start) / DAY)
    return max(MIN_LIMIT, min(max(BAND_LO, min(BAND_HI, (target - w0) / days_left)), target - w0))      # inside the band, never past the target

def target_of(g):
    """pure: the week % the plan aims at: the goal minus the end-of-week reserve (never below 0)."""
    return max(0.0, float(g.get("target", TARGET)) - float(g.get("reserve", RESERVE_DEFAULT)))

def status(week_pct, week_reset, hist, now, target=TARGET):
    """pure: {limit, used, w0, room, hours_left} for today, or None without a week reading."""
    if week_pct is None or week_reset is None or week_reset <= now: return None
    ds, de = pace.day_bounds(week_reset, now)
    w0 = week_at_day_start(hist, ds, week_pct, now)
    limit = soft_limit(w0, week_reset, ds, target)
    used = max(0.0, float(week_pct) - w0)
    return {"limit": limit, "used": used, "w0": w0, "room": limit - used, "hours_left": max(1.0, (min(de, week_reset) - now) / 3600)}

def plan(st, control, cost, lo, hi):
    """pure: lanes for the rest of today. Over the limit -> the floor."""
    if st["room"] <= 0: return int(lo)
    rate = st["room"] / st["hours_left"]
    n = int(round(max(0.0, rate - (control or 0.0)) / (cost or PRIOR_COST)))
    return max(int(lo), min(n, max(int(hi), int(lo))))

def apply(gv, core_lanes, hist, now, g, prev=None):
    """pure: the governor decision -> a new one with the automatic count. g = {step, ceiling, target}. A stop, no week reading or no bounds: the core's count.
    Never raises."""
    try:
        gv = dict(gv); gv["lanes"] = core_lanes
        if gv.get("stop") or gv.get("n_hi") is None: return gv
        st = status(gv.get("week_pct"), gv.get("week_reset"), hist, now, target_of(g))
        if st is None: return gv
        lo = int(gv.get("n_lo") or 0); hi = min(int(gv["n_hi"]), int(g.get("ceiling") or gv["n_hi"]))
        m = lane_cost.measure(hist, now)
        cost = m["cost"] or PRIOR_COST
        n = plan(st, m["control"], cost, lo, hi)
        if prev is not None and st["room"] > 0:             # a burst day (no room) drops to the floor at once; otherwise at most `step` per pass
            s = int(g.get("step", 2)); n = max(int(prev) - s, min(int(prev) + s, n))
        n = max(lo, min(n, max(hi, lo)))
        why = (f"auto lanes: today {st['used']:.1f}% of the soft limit {st['limit']:.1f}% (day start {st['w0']:.0f}%, week {gv['week_pct']:.0f}%, target {g.get('target', TARGET):.0f}% minus reserve {float(g.get('reserve', RESERVE_DEFAULT)):g}%), "
               f"{st['hours_left']:.1f} h left, burn {cost:.2f}%/h per agent{'' if m['cost'] else ' (prior)'} -> {n} lanes (core plan {core_lanes}, was {prev})")
        return {**gv, "lanes": n, "rule": "auto lanes", "why": f"{why}; {gv.get('why', '')}", "auto": {**st, "lanes": n, "cost": cost, "core": core_lanes, "reserve": float(g.get("reserve", RESERVE_DEFAULT)), "target": float(g.get("target", TARGET))}}
    except Exception:
        return {**gv, "lanes": core_lanes} if isinstance(gv, dict) else gv
