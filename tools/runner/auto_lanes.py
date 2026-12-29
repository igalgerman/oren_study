"""#2412 v1: the lane count is AUTOMATIC and week-only. Nobody sets it (no owner, inspector or orchestrator override).
Soft daily limit (uniform use over the week), all from the week meter, the hours left and the target:
  day            = the pace day containing now (pace.day_bounds: starts at the weekly reset's time of day)
  W0             = week % at the start of today (last sample at or before the day start; none -> the oldest sample of today; none at all -> now)
  limit          = (TARGET - W0) / days left including today, at most BAND_HI (18), never more than TARGET - W0, at least MIN_LIMIT
                   #3501 (owner 10 Dec): the days left are WEIGHTED: Friday and Saturday count 1 + week_shape.fri_sat_bonus (config, small), so they get a little more of
                   the week and Sunday to Thursday a little less; the sum over the week is the same target (shape_fn)
                   #2875 (owner): no minimum any more. A week that cannot afford 16 % a day gets less; it rises again by itself when days run lighter.
                   The last ENDGAME_H (48 h) before the reset have no upper band either: what is left is spread over them by the same weights (nothing lost, no burst).
  used_today     = week_pct - W0
  today's room   = limit - used_today ; room <= 0 -> the floor (a burst day is slowed, never stopped hard)
  rate per hour  = room / hours left in the day ; lanes = round((rate - base) / cost). base and cost = forecast.py's measured rates (#2875, the SAME
                   two numbers as the weekly view); without them lane_cost.measure() as before (prior PRIOR_COST)
  pace (#4466)   = the rate is capped at PACE_MAX x today's even hourly rate (limit / day length), so the day's share is spread over the day and not used in bursts;
                   not in the last day before the reset. The floor (n_lo, also 0 when the weekly budget requires it) is never raised by the pace.
  bounds         = [core N_lo (floor, 1 while work is ready), min(core N_hi, ceiling)], at most `step` lanes change per pass.
A day under the limit catches up (the limit follows what is left).
  usage reset (#5529) = the week meter drops RESET_DROP points or more inside the same week. From then to the window end: no daily band and no pace cap; what is left to the
                   target is spread evenly over the hours left (rate = spare / hours to the reset), recomputed every pass.
  5h window (#6455) = the count is the smaller of what the week and the 5-hour window pay (limits.five_lanes); at the 5h cut no floor and no 30-minute hold.
  far_below (#5486) = today's use is under half of the elapsed share of today's limit (usage_alarms LANES-SHORT then compares the plan with the lanes allowed).
  need_lanes (#5529) = the lanes that reach the target, before the ceiling and the step (usage_alarms LANES-SHORT compares it with the lanes allowed). Pure functions, no IO, never raise."""
import pace, lane_cost, limits

TARGET = 99.0           # owner target: the week ends at about 99 %
BAND_HI = 18.0          # the most one day may use, points of the week (owner 5 Dec); the governor agent may calibrate it (gov_rules day_max)
ENDGAME_H = 48.0        # #2875: this close to the reset the upper band is off
RESERVE_DEFAULT = 3.0   # #2437: end-of-week reserve, points of the week kept free (config auto_week_reserve); the plan aims at goal - reserve
PRIOR_COST = 0.20       # %/h per busy agent until a cost is measured
DAY = 86400
PACE_MAX = 2.0          # #4466: the lane rate never goes above this many times the even hourly rate of today's limit (a day that sat idle does not burst at its end)
FAR_BELOW = 0.5         # #5486: today's use under this share of what the elapsed part of the day would have used = far below the day's share
RESET_DROP = 10.0       # #5529: the week meter falling this much inside one week is a usage reset
GLITCH_S = 3600         # #5529: a drop that is undone within this time was one bad reading
WEEK_GRACE_S = 3600     # #5529: a late old-week reading just after the weekly reset is no drop
MIN_LIMIT = 1.0         # #2571: the day limit is never 0.0 (week at the target at day start): the floor lane still starts work

def shape_fn(bonus):
    """pure (#3501, owner 10 Dec): the weekly plan weighs Friday and Saturday (Israel days) a little more: weight 1 + bonus, every other day 1. -> f(a, b) = the weight of
    [a, b) in day units (hour by hour, by the Israel weekday), or None for no bonus (the old even plan). The week target does not change: only how it is spread."""
    try: bonus = float(bonus or 0)
    except (TypeError, ValueError): return None
    if bonus <= 0: return None
    import israel_time
    def f(a, b):
        total, t = 0.0, float(a)
        while t < b:
            step = min(3600.0, b - t)
            total += (1.0 + bonus if israel_time.now_il(t + step / 2).weekday() in (4, 5) else 1.0) * step / DAY
            t += step
        return total
    return f

def week_at_day_start(hist, day_start, week_pct, now, week_start=None):
    """pure: the week % when today started (see module doc). A week meter that dropped inside today (reset) does not occur: today starts at or after the week start.
    #3740: with `week_start` only samples of THIS week count: none from before the weekly reset, and none higher than the reading now (an old-week value that lagged
    past the reset), so the first day of a week starts from the new week's own first sample and its use counts against the daily limit."""
    rows = sorted((h for h in hist or [] if isinstance(h, dict) and isinstance(h.get("at"), (int, float)) and isinstance(h.get("week"), (int, float))
                   and h["at"] <= now and (week_start is None or (h["at"] >= week_start and h["week"] <= float(week_pct) + 1e-9))), key=lambda h: h["at"])
    before = [h for h in rows if h["at"] <= day_start]
    if before: return float(before[-1]["week"])
    today = [h for h in rows if h["at"] > day_start]
    if today: return float(today[0]["week"])
    return float(week_pct)

def reset_since(hist, week_start, now, week_pct):
    """pure (#5529): the time of the first reading after the newest usage reset of this week (a drop of RESET_DROP or more), or None."""
    rows = sorted((h["at"], float(h["week"])) for h in hist or [] if isinstance(h, dict) and isinstance(h.get("at"), (int, float))
                  and isinstance(h.get("week"), (int, float)) and week_start + WEEK_GRACE_S <= h["at"] < now)
    rows.append((now, float(week_pct)))
    since = before = None
    for (_, a), (t, b) in zip(rows, rows[1:]):
        if a - b >= RESET_DROP: since, before = t, a
        elif since is not None and t - since <= GLITCH_S and b >= before - 1: since = None
    return since

def soft_limit(w0, week_reset, day_start, target=TARGET, day_max=BAND_HI, kept=0.0, kept_today=0.0, shape=None):
    """pure: today's soft limit, points of the week: what is left to the target spread over the days left (today included); at most `day_max` except in the
    last ENDGAME_H; at least MIN_LIMIT (#2571), so it may pass the target by that little."""
    days_left = max(1.0, (week_reset - day_start) / DAY)
    if shape:          # #3501: today's share of the WEIGHTED days left (Friday and Saturday weigh a little more); no shape = 1 / days left
        left, today = shape(day_start, week_reset), shape(day_start, min(day_start + DAY, week_reset))
        if left > 0 and today > 0: days_left = left / today
    share = max(0.0, target - w0 - kept) / days_left        # #2875: `kept` = the owner's busy-day points still ahead (owner_days.py), spread over no other day
    if week_reset - day_start > ENDGAME_H * 3600: share = min(share, day_max)
    return max(MIN_LIMIT, min(share + kept_today, target - w0))

def target_of(g):
    """pure: the week % the plan aims at: the goal minus the end-of-week reserve (never below 0)."""
    return max(0.0, float(g.get("target", TARGET)) - float(g.get("reserve", RESERVE_DEFAULT)))

def plan_need(gv, target):
    """pure (#2995): the core need (week-% per hour) re-based on the target the lanes use: need = (C - W - tail) / H - b0, so only C changes -> + (target - C) / H."""
    try:
        need, c, h = gv.get("need"), gv.get("c"), gv.get("hours")
        return None if None in (need, c, h) or not h else need + (target - c) / max(float(h), 0.05)
    except (TypeError, ValueError): return None

def status(week_pct, week_reset, hist, now, target=TARGET, day_max=BAND_HI, margin=None, shape=None):
    """pure: {limit, used, w0, room, hours_left, kept} for today, or None without a week reading. margin(a, b) = the points kept for the owner between a and b."""
    if week_pct is None or week_reset is None or week_reset <= now: return None
    ds, de = pace.day_bounds(week_reset, now)
    ws = pace.week_start(week_reset)
    since = reset_since(hist, ws, now, week_pct)          # #5529: after a usage reset only the readings since it count
    w0 = week_at_day_start(hist, ds, week_pct, now, since or ws)
    end = min(de, week_reset)
    m = margin or (lambda a, b: 0.0)
    limit = soft_limit(w0, week_reset, ds, target, day_max, m(ds, week_reset), m(ds, end), shape)
    used = max(0.0, float(week_pct) - w0)
    kept = m(now, end)                  # what today's limit still holds for the owner: never the factory's room
    weight = shape(ds, end) / ((end - ds) / DAY) if shape and end > ds else 1.0      # #3501: today's weight against a plain day (Friday and Saturday > 1)
    day_h = max(1.0, (de - ds) / 3600)
    free = week_reset <= de                 # #4466: the last day before the reset is not paced: what is left of the week must be usable
    hours_left = max(1.0, (end - now) / 3600)
    room = limit - used - kept
    spare = max(0.0, target - float(week_pct) - m(now, week_reset))
    all_h = max(1.0, (week_reset - now) / 3600)
    share = shape(now, end) / shape(now, week_reset) if shape and end > now else max(0.0, end - now) / max(week_reset - now, 1.0)
    need_rate = spare * share / ((end - now) / 3600) if end - now >= 60 else spare / all_h
    if since:                                             # #5529: even over the hours left, no daily band, no pace cap
        need_rate, free = spare / all_h, True
        room = need_rate * hours_left
        limit = used + room + kept
    far = used < FAR_BELOW * limit * max(0.0, min(1.0, (now - ds) / max(end - ds, 1.0)))      # #5486
    return {"limit": limit, "used": used, "w0": w0, "room": room, "kept": kept, "hours_left": hours_left, "weight": weight, "far_below": far,
            "pace_rate": PACE_MAX * limit / day_h, "pace_free": free, "need_rate": need_rate, "reset_at": since}

def plan(st, control, cost, lo, hi):
    """pure: lanes for the rest of today. Over the limit -> the floor."""
    if st["room"] <= 0: return int(lo)
    rate = st["room"] / st["hours_left"]
    if not st.get("pace_free", True) and st.get("pace_rate") is not None: rate = min(rate, st["pace_rate"])      # #4466: paced over the day: a late hour never takes the whole unused room (it flows to the next days by the week plan)
    n = int(round(max(0.0, rate - (control or 0.0)) / (cost or PRIOR_COST)))
    return max(int(lo), min(n, max(int(hi), int(lo))))

def apply(gv, core_lanes, hist, now, g, prev=None):
    """pure: the governor decision -> a new one with the automatic count. g = {step, ceiling, target, reserve, day_max, rates, margin}. A stop, no week reading or no bounds: the core's count.
    Never raises."""
    try:
        gv = dict(gv); gv["lanes"] = core_lanes
        if gv.get("stop") or gv.get("n_hi") is None: return gv
        st = status(gv.get("week_pct"), gv.get("week_reset"), hist, now, target_of(g), float(g.get("day_max") or BAND_HI), g.get("margin"), g.get("shape"))
        if st is None: return gv
        lo = int(gv.get("n_lo") or 0); hi = min(int(gv["n_hi"]), int(g.get("ceiling") or gv["n_hi"]))
        r = g.get("rates")
        m = {"control": r["base_h"], "cost": r["cost"]} if r else lane_cost.measure(hist, now)      # #2875: the weekly view's own two numbers
        cost = m["cost"] or PRIOR_COST
        five_n = limits.five_lanes(g.get("five"), now)
        if five_n is not None: hi = min(int(gv.get("n_hi_week", gv["n_hi"])), int(g.get("ceiling") or gv.get("n_hi_week", gv["n_hi"])))      # #6455: the week count holds no 5h cap; the 5h window is compared below
        n = plan(st, m["control"], cost, lo, hi)
        need_lanes = int(round(max(0.0, st["need_rate"] - (m["control"] or 0.0)) / cost))
        if prev is not None and st["room"] > 0:             # a burst day (no room) drops to the floor at once; otherwise at most `step` per pass
            s = int(g.get("step", 2)); n = max(int(prev) - s, min(int(prev) + s, n))
        n = max(lo, min(n, max(hi, lo)))
        week_n, binding = n, "week"      # #6455: the smaller of what the two windows pay
        if five_n is not None:
            five_n = min(five_n, max(hi, lo))
            if five_n < n: n, binding, need_lanes = five_n, "5h", min(need_lanes, five_n)      # no LANES-SHORT alarm over the 5h cut
        why = (f"auto lanes: today {st['used']:.1f}% of the soft limit {st['limit']:.1f}% (day start {st['w0']:.0f}%, week {gv['week_pct']:.0f}%, target {g.get('target', TARGET):.0f}% minus reserve {float(g.get('reserve', RESERVE_DEFAULT)):g}%), "
               f"{st['hours_left']:.1f} h left" + (", usage reset seen: the rest is spread evenly to the week's end, no daily band" if st["reset_at"] else "") + (f", {st['kept']:.1f}% of today kept for the owner" if st["kept"] >= 0.05 else "") + f", burn {cost:.2f}%/h per agent{(' (' + r['source'] + ', base ' + format(r['base_h'], '.2f') + '%/h)') if r else '' if m['cost'] else ' (prior)'} -> {n} lanes (core plan {core_lanes}, was {prev})")
        why += f"; week pays {week_n} lanes, " + (f"5h pays {five_n} (5h {g['five']['pct']:.0f}% of cap {g['five']['cap']:.0f}%, {g['five']['k']:.1f}x the week cost)" if five_n is not None else "5h unknown") + f": the {binding} window binds"
        # #2995: plan_target / plan_reserve = the one week target the lanes use (goal - reserve)
        return {**gv, "lanes": n, "rule": "auto lanes", "plan_target": target_of(g), "plan_need": plan_need(gv, target_of(g)), "plan_reserve": float(g.get("reserve", RESERVE_DEFAULT)), "why": f"{why}; {gv.get('why', '')}", "auto": {**st, "week_lanes": week_n, "five_lanes": five_n, "binding": binding, "lanes": n, "need_lanes": need_lanes, "cost": cost, "core": core_lanes, "reserve": float(g.get("reserve", RESERVE_DEFAULT)), "target": float(g.get("target", TARGET))}}
    except Exception:
        return {**gv, "lanes": core_lanes} if isinstance(gv, dict) else gv
