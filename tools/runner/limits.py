"""#6455 the two usage limits of the present plan, week and 5 hours. Pure functions; no IO.
  epoch      = the newest change that makes old costs wrong: the week % fell, the plan's windows changed, or the double period ended.
               forecast.rates() measures again from there (3 points, no 12 h wait) and calls the numbers an estimate until then.
  across     = the dated double period (config usage_double_until, Israel time): a percent counts `usage_double_factor` x as much before it, so the
               hours of the week that lie after it cost that many times more.
  five_lanes = what the 5-hour window can pay, from the same measured cost (x the measured 5h-% per week-%).
  summary    = both limits for the lane line and the panel; split = workers / reviews / control roles / everything else."""
import calendar, time
import israel_time

DROP = 3.0              # points the week % falls at once to count as a drop (a 1-2 point wobble is not one)
GLITCH_S = 3600         # a drop that is undone within this time was one bad reading
WINDOW_S = 5 * 3600
SETTLE_S = 30 * 60      # another set of usage windows is a plan change only after it lasted this long
KINDS = ("five_hour", "seven_day")

def _n(x): return isinstance(x, (int, float)) and not isinstance(x, bool)

def double_end(cfg):
    """the end of the double period (epoch), None when not set or unreadable."""
    try: t = calendar.timegm(time.strptime(str((cfg or {}).get("usage_double_until")), "%Y-%m-%d %H:%M"))
    except ValueError: return None
    return float(t - israel_time.offset_hours(t) * 3600)

def factor(cfg):
    try: return max(1.0, float((cfg or {}).get("usage_double_factor", 2)))
    except (TypeError, ValueError): return 2.0

def _rows(hist, now):
    return sorted((h for h in hist or [] if isinstance(h, dict) and _n(h.get("at")) and h["at"] <= now), key=lambda h: h["at"])

def last_drop(hist, now):
    """-> (time of the first reading after the newest drop of the week %, that reading), or None."""
    rows = [(h["at"], float(h["week"])) for h in _rows(hist, now) if _n(h.get("week"))]
    found = before = None
    for (_, a), (t, b) in zip(rows, rows[1:]):
        if a - b >= DROP: found, before = (t, b), a
        elif found and t - found[0] <= GLITCH_S and b >= before - 1: found = None
    return found

def plan_changed(hist, now):
    """-> the time the newest other set of windows (5h / week) was first seen, when it then lasted SETTLE_S, else None.
    #6711: a shorter set is the gap after a 5-hour reset (only the weekly window in the reading), not a plan change."""
    rows = [(h["at"], frozenset(b.get("kind") for b in h["buckets"] if isinstance(b, dict) and b.get("kind") in KINDS))
            for h in _rows(hist, now) if h.get("buckets")]
    at = kinds = first = last = None            # first / last: when the set of the newest readings was seen first, and that set
    for t, k in rows:
        if not k: continue
        if k != last: first, last = t, k
        if t - first < SETTLE_S or k == kinds: continue
        if kinds is not None: at = first
        kinds = k
    return at

def epoch(hist, now, cfg=None):
    """-> (time, why) of the newest change that makes older costs wrong, else (None, '')."""
    d, p, e = last_drop(hist, now), plan_changed(hist, now), double_end(cfg)
    found = [(t, why) for t, why in ((d and d[0], "week % fell"), (p, "plan change"), (e if e and e <= now else None, "double period ended")) if t]
    return max(found, key=lambda x: x[0]) if found else (None, "")

def across(r, now, end, cfg=None):
    """the rates for the hours from `now` to `end`: the hours after a coming end of the double period cost `factor` x more. `raw` keeps (cost, base)."""
    e = double_end(cfg)
    if not r: return r
    r = {**r, "raw": (r["cost"], r["base_h"])}
    if not e or not end or now >= e or end <= e: return r
    k = 1 + (factor(cfg) - 1) * (end - e) / (end - now)
    own = {"owner_h": r["owner_h"] * k} if "owner_h" in r else {}      # #6488: a part of base_h, scaled with it
    return {**r, **own, "cost": r["cost"] * k, "base_h": r["base_h"] * k}

def five_of(usage):
    """usage.json -> (5h %, 5h reset) from either shape; None when the reading has no 5-hour window."""
    u = usage if isinstance(usage, dict) else {}
    for b in u.get("buckets") or []:
        if isinstance(b, dict) and b.get("kind") == "five_hour": return b.get("pct"), b.get("reset")
    return u.get("five_h_pct"), u.get("five_h_reset")

def five_ratio(hist, since, prior):
    """5h-% per week-% from the samples since `since` (pairs inside one 5h window), `prior` under 3 week points."""
    rows = sorted((h for h in hist or [] if _n(h.get("at")) and h["at"] >= (since or 0) and _n(h.get("week")) and _n(h.get("pct"))), key=lambda h: h["at"])
    pairs = [(b["week"] - a["week"], b["pct"] - a["pct"]) for a, b in zip(rows, rows[1:]) if a.get("reset") == b.get("reset")]
    pairs = [(w, f) for w, f in pairs if w >= 0 and f >= 0]
    week = sum(w for w, _ in pairs)
    return max(1.0, sum(f for _, f in pairs) / week) if week >= DROP else prior

def five_lanes(five, now):
    """five = {pct, reset, cap, k, cost, base} (cost/base in week-% per hour) -> lanes the 5h window can pay until its reset, None without a window."""
    if not five or not _n(five.get("pct")) or not _n(five.get("reset")): return None
    left = max(0.5, (five["reset"] - now) / 3600)      # never the whole rest in the last minutes
    rate = max(0.0, five["cap"] - five["pct"]) / left
    return max(0, int(round((rate - five["k"] * five["base"]) / (five["k"] * five["cost"]))))

def five_input(gv, now, gov, cfg):
    """the 5h window of this decision for five_lanes(), from the same measured cost as the week; None without a window or a cost."""
    r = gv.get("rates")
    if not r or gv.get("pct") is None or not gv.get("reset"): return None
    cost, base = r.get("raw", (r["cost"], r["base_h"]))
    raw = across({"cost": cost, "base_h": base}, now, gv["reset"], cfg)
    return {"pct": gv["pct"], "reset": gv["reset"], "cap": gov["cap_5h"], "k": r.get("k") or gov["k"],
            "cost": raw["cost"], "base": raw["base_h"]}      # r already holds cost_scale / base_scale (forecast.scaled)

def split(rows, sp):
    """usage table rows + the meter split -> week points {workers, reviews, control, else, else_unknown}; else None = unknown (never 0)."""
    import forecast
    group = {"work": "workers", "owner": "workers", "review": "reviews", "oneoff": "reviews", "control": "control", "background": "control", "other": "else"}
    got = {"workers": 0.0, "reviews": 0.0, "control": 0.0, "else": 0.0}
    for r in rows or []:
        if _n(r.get("week_pct")): got[group[forecast.cause_of(r.get("entity"))]] += r["week_pct"]
    unseen = forecast.unrecorded(sp)
    if unseen is not None:      # the meter also holds use this PC does not record: it is nobody's in the factory
        got = {k: v * (1 - unseen) for k, v in got.items()}
        got["else"] += sp["unexplained"]
    out = {k: round(v, 2) for k, v in got.items()}
    if unseen is None and not out["else"]: out["else"] = None
    return {**out, "else_unknown": unseen is None}

def split_text(s):
    other = "unknown" if s["else"] is None else f"{s['else']:.1f}" + ("+ (the rest unknown)" if s["else_unknown"] else "")
    return f"split (week points, 24 h): workers {s['workers']:.1f}, reviews {s['reviews']:.1f}, control {s['control']:.1f}, everything else {other}"

def _even(start_pct, start, cap, end, now):
    return start_pct + (cap - start_pct) * max(0.0, min(1.0, (now - start) / max(end - start, 1.0)))

def summary(gv, hist, now, cap_5h, table):
    """-> {week: {pct, even, reset}, five: the same or None, binding, estimate, split}: even = the pace since the last drop."""
    auto = gv.get("auto") or {}
    week = five = None
    end = gv.get("week_reset")
    if _n(gv.get("week_pct")) and _n(end) and end > now:
        start, p0 = end - 7 * 86400, 0.0
        d = last_drop(hist, now)
        if d and d[0] > start: start, p0 = d
        goal = float(auto.get("target", 100)) - float(auto.get("reserve", 0))
        week = {"pct": gv["week_pct"], "even": _even(p0, start, goal, end, now), "reset": end}
    if _n(gv.get("pct")) and _n(gv.get("reset")) and gv["reset"] > now:
        five = {"pct": gv["pct"], "even": _even(0.0, gv["reset"] - WINDOW_S, cap_5h, gv["reset"], now), "reset": gv["reset"]}
    t = table if isinstance(table, dict) else {}
    return {"week": week, "five": five, "binding": auto.get("binding", "week"), "estimate": (gv.get("rates") or {}).get("source") != "measured",
            "split": split(t.get("rows"), t.get("split"))}

def line(lim):
    """the plain sentence of both limits, for the lane line."""
    def one(name, w):
        if not w: return f"{name} unknown"
        return f"{name} {w['pct']:.0f}% (even pace {w['even']:.0f}%, resets {israel_time.fmt(w['reset'])[5:]})"
    return f"{one('week', lim['week'])}, {one('5h', lim['five'])}: {lim['binding']} binds, cost {'estimate' if lim['estimate'] else 'measured'}"
