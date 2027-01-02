"""#2875 the owner's busy days (owner 8 Dec: on Friday and Saturday they use the plan more: keep a better margin for them, and use the history).
Per Israel day it records how much of the week meter was NOT the factory (usage_split: the owner's other sessions on this PC + use outside it),
.runs/owner_days.json, about 8 weeks. `extras` = the points of the week each weekday needs above a normal day:
  - history decides once a weekday has 2 recorded days (1 is enough for a weekday without a config value, #4949): the HIGHEST of its days in the last
    WINDOW_WEEKS weeks minus a normal day (the median of the other days), each day weighed WEIGHT ** (weeks since the newest recorded day) so the newest
    weeks count most and an old heavy day fades, then drops out (#3616), times SAFETY (#4635; no fixed floor any more: a quiet history holds little).
    A past day last read between noon and 18:00 counts too when it was already above a normal day (#4949);
  - until then the config value ([owner_margin] fri / sat) is used, but from CONFIG_DAYS recorded days it is capped at SAFETY x the highest recorded day (#4635).
ONLINE: from noon, today's own use raises today's margin when it is above what the history expected, and the governor agent may set the factor
margin_scale (0.5 to 2, time limited).
100 % COMES FIRST: while they are not using the plan most of today's margin is released, and nothing is held that the factory could no longer burn
before the reset (plan()).
The lane plan keeps those points free until their hours pass (auto_lanes.py), so the factory does not eat them earlier in the week, and what the
owner did not use goes back to the factory hour by hour. Pure functions; file IO only in load()/record()."""
import atomic_io as AW
import json, os, statistics
from pathlib import Path

import israel_time

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
NAME = "owner_days.json"
KEEP = 60                # days kept
FULL_HOUR = 18           # a day's number counts only when it was written at or after this hour (it is the last 24 h at that moment)
WINDOW_WEEKS = 6         # #3616: only the same weekdays of the last 6 weeks count (an older heavy day has aged out)
SAFETY = 1.5             # #4635: the keep is the history's highest day times this (a stated safety factor), never a single old peak or a fixed floor
CONFIG_DAYS = 7          # #4635: from this many recorded full days the config value is only an upper bound: it never exceeds SAFETY x the highest recorded day
WEIGHT = 0.7             # #3616: a day one week older counts 0.7 times, two weeks 0.49 ...
LIVE_HOUR = 12           # from this hour today's own number adjusts today's margin
IDLE_WINDOW_S = 4 * 3600
IDLE_KEEP = 0.25         # of today's margin when they are not using the plan now
SAFETY_H = 3.0           # nothing is held in the last hours before the reset
MAX_EXTRA = 20.0         # one odd day never holds back more than this
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DEFAULTS = {"enabled": True, "fri": 6.0, "sat": 6.0}

def settings(cfg):
    s = dict(DEFAULTS); s.update((cfg or {}).get("owner_margin") or {}); return s

def load(runs=None):
    try: d = json.loads((Path(runs or RUNS) / NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
    return {k: v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}

def record(split, now, runs=None):
    """Keep today's number from the usage split (only when the split is calibrated). -> True when written. Never raises."""
    try:
        if not split or not split.get("calibrated"): return False
        pts = float(split.get("owner_pc") or 0) + float(split.get("unexplained") or 0)
        t = israel_time.now_il(now)
        days = load(runs)
        days[t.date().isoformat()] = {"pts": round(pts, 2), "hour": t.hour}
        days = dict(sorted(days.items())[-KEEP:])
        p = Path(runs or RUNS); p.mkdir(parents=True, exist_ok=True)
        AW.write_text(p / NAME, json.dumps(days))
        return True
    except Exception: return False

def _full(days):
    """pure: [(date, points)] of the complete days, oldest first."""
    from datetime import date
    out = []
    for k, v in sorted(days.items()):
        try:
            if int(v["hour"]) >= FULL_HOUR: out.append((date.fromisoformat(k), float(v["pts"])))
        except (KeyError, TypeError, ValueError): pass
    return out

def _part_spikes(days, typical, newest):
    """pure: [(date, points)] of the past days last read between LIVE_HOUR and FULL_HOUR that were already above a normal day (#4949: the PC went off early).
    The newest recorded day may still be running: live() handles it."""
    from datetime import date
    out, last = [], max(days, default="")
    for k, v in sorted(days.items()):
        try:
            d, p = date.fromisoformat(k), float(v["pts"])
            if k != last and LIVE_HOUR <= int(v["hour"]) < FULL_HOUR and p > typical and (newest - d).days // 7 < WINDOW_WEEKS: out.append((d, p))
        except (KeyError, TypeError, ValueError): pass
    return out

def _typical(full, set_):
    """pure: (a normal day's points or None, the days inside the window, the newest day). One definition for detail() and live() (#3616): the median of the normal
    (not configured) days of the last WINDOW_WEEKS weeks; with fewer than 3 of them, of all the normal days."""
    newest = full[-1][0] if full else None
    inwin = [(d, p) for d, p in full if (newest - d).days // 7 < WINDOW_WEEKS]
    normal = [p for d, p in inwin if not set_[d.weekday()]]
    if len(normal) < 3: normal = [p for d, p in full if not set_[d.weekday()]]
    return (statistics.median(normal) if len(normal) >= 3 else None), inwin, newest

def _set(s): return {i: max(0.0, float(s.get(n, 0) or 0)) for i, n in enumerate(NAMES)}

def normal_day(days, cfg):
    """pure (#6488): the points of a normal day, the part the busy-day extras do not keep; None = not known, or nothing is kept for them."""
    s = settings(cfg)
    return _typical(_full(days), _set(s))[0] if s["enabled"] else None

def detail(days, cfg):
    """pure: -> {weekday 0=Monday: (extra points, days used, newest day used 'YYYY-MM-DD' or None, source)}. source = 'history' (the days decided), 'floor'
    'config' (no history for that weekday: days = 0). #3616: a window of
    WINDOW_WEEKS weeks, newest weigh more."""
    s = settings(cfg)
    if not s["enabled"]: return {}
    set_ = _set(s)
    full = _full(days)
    typical, inwin, newest = _typical(full, set_)
    spikes = _part_spikes(days, typical, newest) if typical is not None else []
    out = {}
    for w in range(7):
        same = [(d, p) for d, p in inwin if d.weekday() == w]
        x, n, last, src = set_[w], 0, None, "config"
        enough = len(same) >= 2 or not set_[w]      # #4949: without a config value one day decides, else its spike would be kept for only from the second one
        same = sorted(same + [(d, p) for d, p in spikes if d.weekday() == w])
        if typical is not None and same and enough:
            h = max((p - typical) * WEIGHT ** max(0, (newest - d).days // 7) for d, p in same)
            x, n, last, src = max(0.0, h) * SAFETY, len(same), same[-1][0].isoformat(), "history"
        elif len(full) >= CONFIG_DAYS and x > 0: x = min(x, SAFETY * max(p for _, p in full))   # no 2 days of this configured weekday yet: the config value, capped by what was really used
        if x > 0: out[w] = (min(MAX_EXTRA, x), n, last, src)
    return out

def extras(days, cfg):
    """pure: -> {weekday 0=Monday: extra points of the week that day needs}."""
    return {w: v[0] for w, v in detail(days, cfg).items()}

def live(days, cfg, now):
    """pure: ONLINE: what today already shows -> (date, extra points) or None. From noon (then the last 24 h are mostly today), when a normal day is known."""
    t = israel_time.now_il(now)
    v = days.get(t.date().isoformat())
    if not settings(cfg)["enabled"] or t.hour < LIVE_HOUR or not v: return None
    typical = _typical(_full(days), _set(settings(cfg)))[0]      # the same windowed typical day as detail()
    if typical is None: return None
    try: x = float(v["pts"]) - typical
    except (KeyError, TypeError, ValueError): return None
    return (t.date().isoformat(), min(MAX_EXTRA, x)) if x > 0 else None

def ahead(extra, start, end, today=None, quiet=None):
    """pure: the extra points expected between two times (hour by hour, by Israel weekday). today = live(): on that date the larger of the two counts."""
    total, t = 0.0, float(start)
    while t < end and (extra or today):
        step = min(3600.0, end - t)
        d = israel_time.now_il(t + step / 2)
        x = extra.get(d.weekday(), 0.0)
        if today and d.date().isoformat() == today[0]: x = max(x, today[1])
        if quiet and d.date().isoformat() == quiet: x *= IDLE_KEEP        # they are not using it: that day's points go back to the factory
        total += x * step / 86400
        t += step
    return total

def margin_fn(cfg, runs=None, now=None, scale=1.0, quiet=None):
    """-> f(start, end) = points kept for the owner between them: the history, today's own use (online) and the governor's factor. Never raises."""
    try:
        days = load(runs)
        e = extras(days, cfg)
        today = live(days, cfg, now) if now else None
        return lambda a, b: ahead(e, a, b, today, quiet) * scale
    except Exception: return lambda a, b: 0.0

def idle(hist, rates, now):
    """pure: they are not using the plan now: from noon, the week meter moved over the last 4 h by less than 1 point more than the factory explains."""
    import forecast
    if not rates or israel_time.now_il(now).hour < LIVE_HOUR: return False
    pts, hours, busy = forecast.burned(hist, now, IDLE_WINDOW_S)
    if hours < 3: return False
    by = rates.get("by_cause") or {}
    own = rates.get("owner_h", by.get("other", 0.0) + by.get("unknown", 0.0))      # #6592: unrecorded use (the owner's chats among it) is not factory use; #6488: only the part base_h holds
    return pts - (max(0.0, rates["base_h"] - own) + rates["cost"] * busy) * hours < 1.0

def holdable(hist, rates, now, reset, ceiling=24):
    """pure: the most that can still be held back and burned in time if the owner does not use it: how much FASTER the factory could go (up to the
    most lanes it ran in the last day, at least 4) times the hours left before the last SAFETY_H."""
    busy = max([float(h.get("busy") or 0) for h in hist or [] if now - 86400 <= h.get("at", 0) <= now] or [0.0])
    cost = rates["cost"] if rates else 0.2
    spare = cost * max(1.0, min(float(ceiling), max(4.0, busy)) - ((rates or {}).get("busy") or 0.0))
    return spare * max(0.0, (reset - now) / 3600 - SAFETY_H)

def plan(cfg, runs, now, hist=None, rates=None, reset=None, scale=1.0, ceiling=24):
    """The margin the governor uses, f(a, b): history and today's use, less when they are idle, and NEVER more than can still be burned before the
    reset (100 % comes first, owner 8 Dec). Never raises (0 when unreadable)."""
    try:
        quiet = israel_time.now_il(now).date().isoformat() if idle(hist, rates, now) else None
        f = margin_fn(cfg, runs, now, scale, quiet)
        if reset is None or reset <= now: return f
        total = f(now, reset)
        keep = min(1.0, holdable(hist, rates, now, reset, ceiling) / total) if total > 0 else 1.0
        return lambda a, b: f(a, b) * keep
    except Exception: return lambda a, b: 0.0

def history_line(days, n=14):
    """pure: the last n recorded days, 'Fri 11: 9.0' (a part day marked), for the governor's page."""
    from datetime import date
    out = []
    for k, v in sorted(days.items())[-n:]:
        try: d = date.fromisoformat(k); out.append(f"{NAMES[d.weekday()]} {d.day:02d}: {float(v['pts']):.1f}" + ("" if int(v["hour"]) >= FULL_HOUR else " (part)"))
        except (KeyError, TypeError, ValueError): pass
    return ", ".join(out) or "none recorded yet"

def line(days, cfg):
    """pure: 'fri 8.4 (3 days, newest 04 Dec), sat 3.0 (floor), mon 6.0 (config) (from 12 recorded days)' for the governor's page: per weekday the margin and where it
    came from (#3616): the days of the history, the configured floor, or the config value (no history for that weekday)."""
    from datetime import date
    def src(n, last, how):
        if how != "history": return how
        d = date.fromisoformat(last)
        return f"{n} day{'s' if n != 1 else ''}, newest {d.day:02d} {MONTHS[d.month - 1]}"
    parts = [f"{NAMES[w]} {x:.1f} ({src(n, last, how)})" for w, (x, n, last, how) in sorted(detail(days, cfg).items())]
    return (", ".join(parts) or "none") + f" (from {len(_full(days))} recorded days)"
