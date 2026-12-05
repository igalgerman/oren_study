"""#2228: usage BEHIND fixes itself. When the 3 h burn is below behind_ratio of the needed rate (the BEHIND alarm of usage_alarms.py), the governor adds
lanes toward the shortfall: ceil((need - burn) / lane burn), at most N_hi of the core plan, the config ceiling and the ready issues (max_core still gates
core starts downstream). While the GitHub budget guard (budget.py) is not open nothing changes and ONE reason line says 'guard' (no extra lanes would start).
Pure apply(); runner.governor_pass calls it before the pace and the owner override (both still win). Never raises, never sets a stop."""
import math

def apply(gv, burn, ready, guard_level, guard_pool="", cfg=None):
    """-> (gv, note). burn = week-% per hour burned over the alarm window (usage_alarms.burn_3h) or None; ready = ready issues or None.
    note = the reason line when BEHIND wants lanes but the guard refuses starts, else None."""
    cfg = cfg or {}
    try:
        need, n = gv.get("need"), int(gv.get("lanes") or 0)
        if gv.get("stop") or gv.get("pace_brake") or not need or need <= 0 or burn is None or not ready: return gv, None
        if burn >= float(cfg.get("usage_behind_ratio", 0.5)) * need: return gv, None
        cap = min(int(gv.get("n_hi") if gv.get("n_hi") is not None else n), int(cfg.get("governor_ceiling", 16)), int(ready))
        if cap <= n: return gv, None
        if guard_level != "normal":
            return gv, f"BEHIND: no extra lanes, GitHub budget guard is {guard_level}" + (f" ({guard_pool})" if guard_pool else "") + ": starts are refused until it opens"
        extra = max(1, math.ceil((need - burn) / max(float(gv.get("b") or 0.2), 0.05)))
        to = min(cap, n + extra)
        return {**gv, "lanes": to, "rule": f"behind +{to - n}",
                "why": f"BEHIND: burn {burn:.2f}%/h of {need:.2f}%/h needed: {n} -> {to} lanes; {gv.get('why', '')}"}, None
    except Exception: return gv, None

def once(key, st, now, every=3600):
    """Pure-ish: True (and records it in st) when `key` was not logged within `every` seconds."""
    if key in st and now - st[key] < every: return False
    st[key] = now; return True
