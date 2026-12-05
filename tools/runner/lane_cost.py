"""#1342 (step 13 of #1332): the governor's lane count from the MEASURED cost of an agent hour.
  lanes = (budget per hour - control use per hour) / use per busy agent-hour, inside the floor and the maximum.
All three numbers come from the usage samples the governor keeps (usage_hist: `week` meter, `busy` lanes, `stages` running review/test/resolve runs):
  control use per hour  = week points per hour over the passes with NO busy agent (owner chats + control sessions); unknown (counted as 0) while no such pass
  use per busy agent-hour = (points moved while agents were busy - control x time) / busy agent-hours, over the last 24 h
  budget per hour       = what lands the week on the daily pace target (pace.py, usage_pace_daily) 24 h from now, never past C (99 - reserve), never negative:
                          behind the target it is bigger (it can RAISE lanes), ahead it is smaller
Floor = the core's N_lo (1 while work is ready), maximum = the core's N_hi (ready work, 5h cap, ceiling); at most `step` lanes change per pass.
A missing or too thin measure, a missing week reading, the pace target off (usage_pace_daily = 0) or no bounds: the core's own count, unchanged.
Who may change the count: this step alone (after the AI overlay). The AI governor only orders issues; whatever lane count it answers is ignored here.
The owner's override (runner.override_step, after this step) always wins, a stop is never lifted, and the pace brake / week hard stops stay separate.
Off switch: the existing lane override (`runner.py --lanes-mode <N>`). Pure functions, no IO, never raises."""
import pace

SPAN_S = 24 * 3600              # the measure looks at the last 24 h
MAX_GAP_H = 1.0                 # a pair of samples further apart than this is a gap, not a measure (as burn_fit)
HORIZON_H = 24.0                # the budget aims at the daily pace target this far ahead
IDLE_MIN_H = 0.75               # idle hours needed before the control use counts as measured (as burn_fit)
BUSY_MIN_H = 2.0                # busy agent-hours needed before the cost counts as measured
MOVED_MIN = 2.0                 # points the meter must have moved while agents were busy (it reads whole points)
COST_MIN = 0.02                 # %/h per agent: a cost that measures below this is noise (as burn_fit's floor), never a divisor

def _num(x): return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None

def measure(hist, now, span=SPAN_S):
    """pure: usage_hist samples -> {control, cost, busy_h, idle_h}; control / cost None = unknown (never 0). Only the samples since the last weekly reset."""
    out = {"control": None, "cost": None, "busy_h": 0.0, "idle_h": 0.0}
    try:
        rows = sorted((h for h in hist or [] if isinstance(h, dict) and _num(h.get("at")) is not None and _num(h.get("week")) is not None
                       and now - span <= h["at"] <= now), key=lambda h: h["at"])
        for i in range(len(rows) - 1, 0, -1):                    # the meter dropped = the weekly reset: only what came after it
            if rows[i]["week"] < rows[i - 1]["week"]: rows = rows[i:]; break
        busy_p, idle_p = [], []                                   # (dt h, points, agents)
        for a, b in zip(rows, rows[1:]):
            dt = (b["at"] - a["at"]) / 3600; dw = b["week"] - a["week"]
            if dt <= 0 or dt > MAX_GAP_H or dw < 0: continue
            n = (_num(a.get("busy")) or 0) + (_num(a.get("stages")) or 0)
            (busy_p if n > 0 else idle_p).append((dt, dw, n))
        out["busy_h"] = sum(dt * n for dt, _, n in busy_p); out["idle_h"] = sum(dt for dt, _, _ in idle_p)
        ctl = sum(dw for _, dw, _ in idle_p) / out["idle_h"] if out["idle_h"] >= IDLE_MIN_H else None
        out["control"] = ctl
        moved = sum(dw for _, dw, _ in busy_p)
        if out["busy_h"] < BUSY_MIN_H or moved < MOVED_MIN: return out
        cost = (moved - (ctl or 0.0) * sum(dt for dt, _, _ in busy_p)) / out["busy_h"]
        out["cost"] = cost if cost >= COST_MIN else None
    except Exception: return {"control": None, "cost": None, "busy_h": 0.0, "idle_h": 0.0}
    return out

def burn_per_agent_h(hist, now, span=SPAN_S):
    """#2437: THE burn definition, shared by the governor (cost per agent hour) and usage_report (the line's 'per busy agent-hour'):
    week points per busy agent-hour (running agents + stage runs) net of the control use, on the samples of the span since the last weekly reset,
    gaps over MAX_GAP_H left out. None = unknown (too thin), never 0."""
    return measure(hist, now, span)["cost"]

def budget_h(week_pct, week_reset, now, daily, c):
    """pure: points per hour to spend so the week meter reaches the daily pace target HORIZON_H from now (at most C, at least 0). None when the week
    reading, the reset or the pace target (daily <= 0) is missing."""
    try:
        if week_pct is None or week_reset is None or week_reset <= now or not daily or daily <= 0: return None
        h = max(1.0, min(HORIZON_H, (week_reset - now) / 3600))
        goal = pace.target(week_reset, now + h * 3600, daily)
        if c is not None: goal = min(goal, float(c))
        return max(0.0, (goal - float(week_pct)) / h)
    except Exception: return None

def plan(budget, control, cost, lo, hi):
    """pure: the formula, rounded to the nearest lane, inside [lo, hi] (lo wins when hi < lo)."""
    n = int(round(max(0.0, budget - (control or 0.0)) / cost))
    return max(int(lo), min(n, int(hi)))

def apply(gv, core_lanes, hist, now, g, prev=None):
    """pure: the governor decision `gv` (after the AI overlay) + `core_lanes` (the core plan's count BEFORE the AI overlay) -> a new decision.
    With a usable measure the count is the measured-cost one; otherwise the core's own count (never the AI's). A stop, or any error: gv unchanged
    except the count back to the core's. g = {daily, step}."""
    try:
        gv = dict(gv)
        gv["lanes"] = core_lanes                                  # the AI governor has no say in the count (its `order` etc. stay)
        if gv.get("stop") or gv.get("n_hi") is None: return gv
        lo, hi = int(gv.get("n_lo") or 0), int(gv["n_hi"])
        bud = budget_h(gv.get("week_pct"), gv.get("week_reset"), now, g.get("daily"), gv.get("c"))
        m = measure(hist, now)
        if bud is None or m["cost"] is None: return gv
        n = plan(bud, m["control"], m["cost"], lo, hi)
        if prev is not None: n = max(int(prev) - int(g.get("step", 2)), min(int(prev) + int(g.get("step", 2)), n))
        n = max(lo, min(n, max(hi, lo)))
        ctl = m["control"]
        why = (f"measured cost: budget {bud:.2f}%/h toward the daily target, control {'unknown' if ctl is None else f'{ctl:.2f}%/h'}, "
               f"{m['cost']:.2f}%/h per busy agent-hour -> {n} lanes (core plan {core_lanes})")
        return {**gv, "lanes": n, "rule": "measured cost", "why": f"{why}; {gv.get('why', '')}",
                "cost": {"lanes": n, "budget_h": bud, "control": ctl, "per_agent_h": m["cost"], "busy_h": m["busy_h"], "core": core_lanes}}
    except Exception:
        return {**gv, "lanes": core_lanes} if isinstance(gv, dict) else gv
