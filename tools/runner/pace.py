"""#1337 (step 2 of #1332): the DAILY PACE TARGET of the governor, with no automatic hard freeze (replaces the temporary week watch).
ONE place holds the target: `DEFAULT_DAILY` (14 points of the weekly usage meter per day, config `usage_pace_daily`; 0 = off).
It is a pace, not a ceiling: the target grows linearly over the week, `target(now) = daily * days since the week started`.
Day boundary (#1387 follows it): a day starts at the weekly reset's own time of day, i.e. at week_start + k * 24 h (day_bounds).
  behind / on pace  -> nothing changes; the governor speeds up again by itself
  ahead (0 < diff)  -> fewer lanes (a share of them, down to 1) and non-urgent work waits (`wake_factor`: control notes wait longer)
  far ahead (diff >= usage_pace_far, default 7 points = half a day) -> #1516 the BRAKE: 0 lanes for at most 1 hour (BRAKE_S), then 1 lane for a check
    (CHECK_S), then the brake again while still far ahead; it ends when the pace is no longer far ahead. The brake is the only 0 besides the safety stop
  the owner's override always wins (apply() does nothing while one is active); a week on course to pass its limit alerts the owner
The pace NEVER sets `stop`, never writes the `frozen` flag and never touches the week hard stops (governor_week_stop stays separate).
The watchdog's `pace_tick` writes .runs/pace.json (so a restart keeps the level, its hysteresis and the alert clock); runner.governor_pass
reads it (apply). Off: `usage_pace_daily = 0`. Pure functions; file IO only in tick()/load()."""
import json, os, time
import pc_down as PD
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
DAY = 86400
DEFAULT_DAILY = 14              # THE daily target (points of the weekly meter per day); config usage_pace_daily overrides, 0 = off
DEFAULT_FAR = 7.0               # points ahead of the target = "far ahead" (half a day)
DEFAULT_LIMIT = 100.0           # a projected week at/above this alerts the owner
ALERT_EVERY_S = 12 * 3600       # at most one owner alert per 12 h while the week stays on course to pass its limit
BRAKE_S = 3600                  # #1516: the far-ahead brake holds 0 lanes for at most this long
CHECK_S = 15 * 60               # then 1 lane for this long (a fresh usage reading), then the brake may start again
FAR_OUT = 0.8                   # hysteresis: far ahead ends below FAR_OUT * far
URGENT = ("P0", "express", "main-red")      # labels whose work still starts far ahead of pace

def daily(cfg):
    try: return float((cfg or {}).get("usage_pace_daily", DEFAULT_DAILY))
    except (TypeError, ValueError): return float(DEFAULT_DAILY)

def week_start(week_reset): return week_reset - 7 * DAY

def target(week_reset, now, daily_pts):
    """pure: cumulative target (points) at `now`: daily points per day since the week started, 0 before it, at most 7 days' worth."""
    return daily_pts * max(0.0, min(7.0, (now - week_start(week_reset)) / DAY))

def day_bounds(week_reset, now):
    """pure: (start, end) of the pace day containing `now` (days start at the weekly reset's time of day; the week's first day starts at week_start)."""
    k = max(0, min(6, int((now - week_start(week_reset)) // DAY)))
    s = week_start(week_reset) + k * DAY
    return s, s + DAY

def projected(hist, week_pct, week_reset, now, span=DAY):
    """pure: the week % at the reset if the last `span` s of burn continues. None when the history is too short (< 2 samples, < 2 h) = unknown."""
    rows = sorted((h for h in hist if isinstance(h.get("week"), (int, float)) and now - span <= h.get("at", 0) <= now), key=lambda h: h["at"])
    for i in range(len(rows) - 1, 0, -1):      # #3778 only the samples since the last weekly reset (the old week's burn is not this week's pace)
        if rows[i]["week"] < rows[i - 1]["week"]: rows = rows[i:]; break
    if len(rows) < 2 or week_pct is None or week_reset is None: return None
    hours = (rows[-1]["at"] - rows[0]["at"]) / 3600
    if hours < 2: return None
    burn = sum(max(0, b["week"] - a["week"]) for a, b in zip(rows, rows[1:]))      # a drop = reset, ignored
    hours = max(PD.up_hours(rows[0]["at"], rows[-1]["at"], PD.load()), 0.5)      # #3564: up hours only
    return week_pct + burn / hours * max(0.0, (week_reset - now) / 3600)

SLOPE_MIN_H = 22.0              # (#2579: scaled by span/24 h, so an 8 h window accepts 7.3 h of samples on purpose)              # #1654: a projection needs a slope over about a day (a 6 h fit of whole-point samples made a false 131%); 22 h of samples inside the 24 h window count as "24 h" (the samples are not exactly on the hour)

SLOPE_H = 8                     # #2579: the default slope window in hours (config usage_slope_h): the recent slope, not the whole burst of the day

def slope_span(cfg=None):
    """pure (#2579): the slope window in seconds: config `usage_slope_h` (> 0), else SLOPE_H hours."""
    try: h = float((cfg or {}).get("usage_slope_h") or 0)
    except (TypeError, ValueError): h = 0
    return (h if h > 0 else SLOPE_H) * 3600

def _cfg_span():
    try:
        import localcfg; return slope_span(localcfg.load(HERE))
    except Exception: return slope_span()

def slope_projection(hist, week_pct, week_reset, now, span=None, min_h=None):
    """pure (#1654): the week % at the reset if the burn of the last `span` s (the configured window, 8 h by default) continues -> (percent, name of the slope) or (None, '').
    The slope of the configured window (usage_slope_h, default 8 h; `span`) is used when the samples (since the last weekly reset) cover at least `min_h` hours; else (None, ''): the caller says there is no
    slope yet. Never a fit over fewer hours."""
    if week_pct is None or week_reset is None or week_reset <= now: return None, ""
    span = span or _cfg_span()
    min_h = min_h if min_h is not None else SLOPE_MIN_H * span / DAY      # #2579: 22 of 24 h scales with the window (7.3 of 8 h)
    left = (week_reset - now) / 3600
    rows = sorted((h for h in hist or [] if isinstance(h.get("week"), (int, float)) and now - span <= h.get("at", 0) <= now), key=lambda h: h["at"])
    for i in range(len(rows) - 1, 0, -1):                          # only the samples since the last weekly reset
        if rows[i]["week"] < rows[i - 1]["week"]: rows = rows[i:]; break
    if len(rows) >= 2:
        hours = (rows[-1]["at"] - rows[0]["at"]) / 3600
        if hours >= min_h: return float(week_pct) + (rows[-1]["week"] - rows[0]["week"]) / hours * left, f"{span / 3600:g} h slope"
    return None, ""

def level_of(diff, far, prev="behind"):
    """pure: 'behind' (diff <= 0) | 'ahead' | 'far'. Far ahead starts at diff >= far and ends below FAR_OUT * far (no flapping)."""
    if diff >= far or (prev == "far" and diff >= FAR_OUT * far): return "far"
    return "ahead" if diff > 0 else "behind"

def evaluate(week_pct, week_reset, hist, now, daily_pts, far=DEFAULT_FAR, limit=DEFAULT_LIMIT, prev=None):
    """pure: -> the pace state dict (what pace.json holds, without the alert clock). daily_pts 0 / no week reading -> level 'off' / 'unknown'."""
    prev = prev or {}
    if not daily_pts or daily_pts <= 0: return {"level": "off", "at": now}
    if week_pct is None or week_reset is None or week_reset <= now: return {"level": "unknown", "at": now}
    import limits
    drop = limits.last_drop(hist, now)                    # #6455: after a drop of the week % the pace counts from it, not from the week's start
    if drop and drop[0] > week_start(week_reset) + DAY / 24: tg = drop[1] + daily_pts * (now - drop[0]) / DAY
    else: tg = target(week_reset, now, daily_pts)
    diff = float(week_pct) - tg
    lv = level_of(diff, far, prev.get("level") if prev.get("week_reset") == week_reset else "behind")
    pv = prev if prev.get("week_reset") == week_reset and prev.get("level") == "far" else {}
    b0 = pv.get("brake_since")
    out_b = {}
    if lv == "far":     # #1516: a new brake starts when none is running or the check window after the last one is over
        if b0 is None or now >= b0 + BRAKE_S + CHECK_S: b0 = now
        out_b = {"brake_since": b0, "brake_until": b0 + BRAKE_S}
    proj = projected(hist, float(week_pct), week_reset, now)
    return {"level": lv, "diff": diff, "target": tg, "week_pct": float(week_pct), "week_reset": week_reset, "daily": daily_pts, "far": far,
            "projected": proj, "over_limit": proj is not None and proj >= limit, "limit": limit, "at": now, **out_b}

def week_of(usage):
    """pure: usage.json dict -> (week %, week reset epoch), either None when missing (new `buckets` shape or the old week_pct / week_reset fields)."""
    if not isinstance(usage, dict): return None, None
    bk = {b.get("kind"): b for b in (usage.get("buckets") or []) if isinstance(b, dict)} if usage.get("buckets") is not None else {}
    w = bk.get("seven_day", {}).get("pct", usage.get("week_pct")) if bk else usage.get("week_pct")
    r = bk.get("seven_day", {}).get("reset", usage.get("week_reset")) if bk else usage.get("week_reset")
    try:
        from datetime import datetime
        r = float(r) if isinstance(r, (int, float)) else datetime.fromisoformat(str(r).replace("Z", "+00:00")).timestamp()
        return (None if w is None else float(w)), r
    except (TypeError, ValueError): return None, None

def alert_due(st, prev, now):
    """pure: True once per ALERT_EVERY_S while the projection stays over the limit (the clock is kept in pace.json across restarts)."""
    return bool(st.get("over_limit")) and now - float((prev or {}).get("alert_at", 0)) >= ALERT_EVERY_S

def alert_text(st):
    return (f"PACE: the week is on course to end at about {st['projected']:.0f}% (limit {st['limit']:.0f}%): week {st['week_pct']:.0f}% now, "
            f"{st['diff']:+.0f} points against the daily target ({st['daily']:.0f}/day). The governor slows down by itself ({st['level']}); nothing is frozen."
            + (f" {st['split']}." if st.get("split") else ""))

def load(runs=None):
    try: d = json.loads((Path(runs or RUNS) / "pace.json").read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def tick(now, week_pct, week_reset, hist, cfg, alert, runs=None, log=print, split=""):
    """Watchdog hook (every minute or so): evaluate, keep .runs/pace.json, alert the owner when due. alert(text) = the owner push.
    Never raises, never freezes, changes no lane itself. -> the state."""
    runs = Path(runs or RUNS)
    try:
        prev = load(runs)
        st = evaluate(week_pct, week_reset, hist, now, daily(cfg), float((cfg or {}).get("usage_pace_far", DEFAULT_FAR)),
                      float((cfg or {}).get("usage_pace_limit", DEFAULT_LIMIT)), prev)
        st["alert_at"] = prev.get("alert_at", 0)
        if split: st["split"] = split              # #1306: how much of the burn is the system's own (usage_split.sentence)
        if alert_due(st, prev, now):
            try: alert(alert_text(st)); st["alert_at"] = now
            except Exception as e: log(f"pace alert failed: {e!r}")
        if st["level"] != prev.get("level"): log(f"pace: {prev.get('level', '-')} -> {st['level']} ({st.get('diff', 0):+.1f} points vs target)")
        runs.mkdir(exist_ok=True)
        (runs / "pace.json").write_text(json.dumps(st), encoding="utf-8")
        return st
    except Exception as e:
        log(f"pace tick failed: {e!r}"); return {"level": "unknown", "at": now}

def fresh(st, now, max_age=15 * 60, gaps=None):
    """#3564: the age does not count PC-off hours (a reading is 'unknown' only when truly unavailable)."""
    return isinstance(st, dict) and st.get("level") in ("behind", "ahead", "far") and PD.up_age(st.get("at", 0), now, PD.load() if gaps is None else gaps) < max_age

def apply(gv, st, now, override_active=False):
    """pure: the pace's effect on one governor decision (runner.governor_pass, BEFORE the owner override). -> new gv.
    Never sets `stop`; no fresh state, a stop, an active owner override or level 'behind' change nothing (speeds up by itself)."""
    if gv.get("rule") == "auto lanes": return gv      # #2412: the soft daily limit sets the count (floor 1, never a hard stop)
    if override_active or not fresh(st, now) or st["level"] == "behind" or gv.get("stop"): return gv
    n = int(gv.get("lanes") or 0)
    if st["level"] == "far":
        until = st.get("brake_until") or 0
        if now < until:      # #1516: the brake: 0 lanes (not a stop); the floor clamp keeps it (pace_brake)
            out = {**gv, "lanes": 0, "pace_brake": True}
            why = f"pace brake: more than {st['far']:.0f} points ahead (+{st['diff']:.0f}), 0 lanes until {until_text(until)} (1 h at most)"
        else:                # the check: back to 1 lane until the brake may start again
            out = {**gv, "lanes": min(n, 1)}
            why = f"pace far ahead (+{st['diff']:.0f} points): 1 lane for a check"
    elif gv.get("rule") == "measured cost":      # #1342: that count already aims at this daily target (lane_cost.py): no second cut on top
        return {**gv, "pace": {"level": st["level"], "diff": st["diff"], "target": st["target"], "brake_until": st.get("brake_until")}}
    else:
        keep = max(1, int(n * max(0.0, 1 - st["diff"] / st["far"]) + 0.999))     # a falling share of the lanes, never below 1
        out = {**gv, "lanes": min(n, keep)}
        why = f"pace ahead (+{st['diff']:.0f} points): {n} -> {out['lanes']} lanes, non-urgent work waits"
    if st.get("split"): why += f" [{st['split']}]"     # #1306
    out["pace"] = {"level": st["level"], "diff": st["diff"], "target": st["target"], "brake_until": st.get("brake_until")}
    out["why"] = why + "; " + gv.get("why", "")
    if not str(gv.get("rule") or "").startswith("night floor 0"):   # #1491: the night floor 0 keeps its real rule name (the pace is only noted in why/pace)
        out["rule"] = "pace brake" if out.get("pace_brake") else "pace " + st["level"]
    return out

def until_text(t):
    import israel_time
    return israel_time.fmt(t)[-5:]

def urgent(labels):
    """pure: work that starts even far ahead of pace: P0, express, main-red."""
    return bool(set(URGENT) & set(labels or []))

def wake_factor(st, now):
    """pure: how much longer a NON-URGENT control wake waits: 1 behind/unknown/off, 2 ahead, 4 far ahead (notes.flush)."""
    if not fresh(st, now): return 1
    return {"ahead": 2, "far": 4}.get(st["level"], 1)


# ---- #2005 the verdict: ONE command, plain words, under 15 lines. It reads numbers that already exist (governor.json, the usage samples, credit_pace, the gh cache, stats); no new meter.
# The end date is the credit renewal day: config [credit_review] credit_day (29) + credit_monthly_usd (200), the same keys credit_pace.py reads. The week's end is the weekly reset.
def _jl(path):
    try: return [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]
    except (OSError, ValueError): return []

def verdict(runs=None, cfg=None, now=None, today=None, cache=None, events=None):
    """-> the verdict text (a few lines, never a traceback): week meter vs pace, lanes, credit vs the needed daily spend, backlog, and 'finish by the end date: YES/NO' with the change to make."""
    import credit_pace
    from datetime import date
    runs, cfg, now, today = Path(runs or RUNS), cfg or {}, now or time.time(), today or date.today()
    try: gv = json.loads((runs / "governor.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): gv = {}
    hist = _jl(runs / "usage_hist.jsonl")
    ev = _jl(runs / "stats.jsonl") if events is None else events
    w, reset = gv.get("week_pct"), gv.get("week_reset")
    daily_pts, limit, under = daily(cfg), float(cfg.get("usage_pace_limit", DEFAULT_LIMIT)), float(cfg.get("usage_underuse_pct", 94))      # the UNDERUSE threshold of usage_alarms
    proj, why_fix = None, []
    lines = []
    if w is None or reset is None or reset <= now: lines.append("Week: no usage reading now (the governor has no week number)")
    else:
        tg = target(reset, now, daily_pts)
        proj = gv.get("week_projected") if gv.get("rates") else slope_projection(hist, float(w), reset, now)[0]      # #2875: the governor's measured forecast when it has one
        lines.append(f"Week: {w:.0f}% used, target {tg:.0f}% ({daily_pts:.0f}/day), " + (f"on course for {proj:.0f}% at the reset (limit {limit:.0f}%)" if proj is not None else "no 24 h slope yet, so no projection"))
        if proj is not None and proj >= limit: why_fix.append("week: lower governor_ceiling or park low-priority issues, the week would pass its limit")
        elif proj is not None and proj < under: why_fix.append(f"week: add ready issues, {under - proj:.0f}% of the week would be left over")
    busy = int(hist[-1].get("busy") or 0) if hist else 0
    lines.append(f"Lanes: {gv.get('lanes', '?')} now, {busy} busy, {gv.get('ready', '?')} ready issues")
    ci = credit_pace.compute(cfg, runs, now, today)
    if ci["status"] in ("unknown", "expired"): lines.append(ci["line"])
    else:
        lines.append(f"Credit: {ci['balance']:.2f} USD to spend by {ci['expires']} (renews day {credit_pace.settings(cfg)['credit_day']}, {ci['days_left']} days"
                     + (", console note, limit headroom" if ci.get("from_console") else "") + f"): need {ci['need_per_day']:.2f} USD/day, spent {ci['spent_24h']:.2f} USD in 24 h ({ci['status']})")
        if ci["status"] == "behind": why_fix.append(f"credit: spend about {ci['need_per_day'] - ci['spent_24h']:.2f} USD more per day (credit-lane jobs); unused credit is lost at renewal")
    c = cache or {}
    merged = sorted(t for t in __import__("eta").merged_events(ev).values() if now - 7 * DAY < t <= now)
    lines.append(f"Backlog: {sum(__import__('no_lane').is_task(i) for i in c.get('open') or [])} open issues, {c.get('open_prs', 0)} open PRs; merged {sum(t > now - DAY for t in merged)} in 24 h, {len(merged) / 7:.1f}/day over 7 days" + ("" if cache else " (no gh cache)"))
    lines.append("Finish by the end date: " + ("YES" if not why_fix else "NO"))
    lines += [f"Change: {x}" for x in why_fix]
    return ("Verdict: " + ("ON TRACK" if not why_fix else "NEEDS ACTION") + "\n" + "\n".join(lines))

def main(argv):
    if argv[:1] != ["verdict"]: print("usage: pace.py verdict"); return 2
    import localcfg, ghcache
    print(verdict(cfg=localcfg.load(HERE), cache=ghcache.load())); return 0

if __name__ == "__main__":
    import sys; sys.exit(main(sys.argv[1:]))
