"""#2875 the owner's busy days (owner 8 Dec: on Friday and Saturday they use the plan more: keep a better margin for them, and use the history).
Per Israel day it records how much of the week meter was NOT the factory (usage_split: the owner's other sessions on this PC + use outside it),
.runs/owner_days.json, about 8 weeks. `extras` = the points of the week each weekday needs above a normal day:
  - history decides once a weekday has 2 recorded days: the HIGHEST of its last 4 minus a normal day (the median of the other days);
  - until then the config value ([owner_margin] fri / sat) is used, and later a configured day never gets less than half of it.
ONLINE: from noon, today's own use raises today's margin when it is above what the history expected, and the governor agent may set the factor
margin_scale (0.5 to 2, time limited).
100 % COMES FIRST: while they are not using the plan most of today's margin is released, and nothing is held that the factory could no longer burn
before the reset (plan()).
The lane plan keeps those points free until their hours pass (auto_lanes.py), so the factory does not eat them earlier in the week, and what the
owner did not use goes back to the factory hour by hour. Pure functions; file IO only in load()/record()."""
import json, os, statistics
from pathlib import Path

import israel_time

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
NAME = "owner_days.json"
KEEP = 60                # days kept
FULL_HOUR = 18           # a day's number counts only when it was written at or after this hour (it is the last 24 h at that moment)
LAST = 4                 # same weekdays looked at
LIVE_HOUR = 12           # from this hour today's own number adjusts today's margin
IDLE_WINDOW_S = 4 * 3600
IDLE_KEEP = 0.25         # of today's margin when they are not using the plan now
SAFETY_H = 3.0           # nothing is held in the last hours before the reset
MAX_EXTRA = 20.0         # one odd day never holds back more than this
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
        tmp = p / (NAME + ".tmp"); tmp.write_text(json.dumps(days), encoding="utf-8"); os.replace(tmp, p / NAME)
        return True
    except Exception: return False

def _full(days):
    """pure: [(weekday, points)] of the complete days, oldest first."""
    from datetime import date
    out = []
    for k, v in sorted(days.items()):
        try:
            if int(v["hour"]) >= FULL_HOUR: out.append((date.fromisoformat(k).weekday(), float(v["pts"])))
        except (KeyError, TypeError, ValueError): pass
    return out

def extras(days, cfg):
    """pure: -> {weekday 0=Monday: extra points of the week that day needs}."""
    s = settings(cfg)
    if not s["enabled"]: return {}
    full = _full(days)
    set_ = {i: max(0.0, float(s.get(n, 0) or 0)) for i, n in enumerate(NAMES)}
    normal = [p for w, p in full if not set_[w]]
    typical = statistics.median(normal) if len(normal) >= 3 else None
    out = {}
    for w in range(7):
        same = [p for d, p in full if d == w][-LAST:]
        x = set_[w]
        if typical is not None and len(same) >= 2: x = max(max(same) - typical, set_[w] / 2)
        if x > 0: out[w] = min(MAX_EXTRA, x)
    return out

def live(days, cfg, now):
    """pure: ONLINE: what today already shows -> (date, extra points) or None. From noon (then the last 24 h are mostly today), when a normal day is known."""
    t = israel_time.now_il(now)
    v = days.get(t.date().isoformat())
    if not settings(cfg)["enabled"] or t.hour < LIVE_HOUR or not v: return None
    set_ = settings(cfg)
    normal = [p for w, p in _full(days) if not float(set_.get(NAMES[w], 0) or 0)]
    if len(normal) < 3: return None
    try: x = float(v["pts"]) - statistics.median(normal)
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
    own = (rates.get("by_cause") or {}).get("other", 0.0)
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
    """pure: 'fri 6.0, sat 8.2 (from 12 recorded days)' for the governor's page."""
    e = extras(days, cfg)
    return (", ".join(f"{NAMES[w]} {x:.1f}" for w, x in sorted(e.items())) or "none") + f" (from {len(_full(days))} recorded days)"
