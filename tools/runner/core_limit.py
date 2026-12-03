"""#903: the core limit follows a rule, not an owner question. A deterministic rule (no AI), run by the runner pass next to the governor:
+1 when lanes are free, a ready core issue has waited 30+ min and the conflict rounds per merged core PR (last 24 h) are at or below
`core_conflict_rate`; -1 when that rate is above it; never outside `max_core_min`..`max_core_max`; at most one step per hour; each step is
logged with its reason and shown on the panel line. `max_core` set in config.toml is the owner's override: the rule is off then.
State: .runs/core_limit.json {limit, at (last change), reason}. No state yet = `max_core_max` (today's value), so nothing changes at deploy."""
import json, time

STEP_S, WAIT_S, DAY_S = 3600, 1800, 24 * 3600

def bounds(cfg):
    lo, hi = int(cfg.get("max_core_min", 3)), int(cfg.get("max_core_max", 8))
    return lo, max(lo, hi)

def counts(events, now, window_s=DAY_S, core=frozenset()):
    """Pure: stats events -> (merge-conflict rounds, merged core PRs) of core work in the last window_s. Core work = lane 'core' or an issue
    number in `core` (the watchdog logs its resolve rounds with lane ''). A conflict round = a `resolve` event caused by a merge conflict:
    cause 'conflict' (a runner round) or by 'watchdog' (it resolves only CONFLICTING PRs); CI-red and push rounds do not count."""
    ev = [e for e in events if (e.get("lane") == "core" or e.get("issue") in core) and e.get("ts", 0) > now - window_s]
    return (sum(e.get("event") == "resolve" and (e.get("cause") == "conflict" or e.get("by") == "watchdog") for e in ev),
            sum(e.get("event") == "merged" for e in ev))

def wait_since(prev, waiting, now):
    """Pure: when did core issues start waiting for the limit? prev = the stored time (or None); waiting = core issues held by the limit now.
    -> the start time while any waits, None when none waits (an edit of the issue never resets it, unlike updatedAt)."""
    return (prev or now) if waiting else None

def notice(before, after, why):
    """The owner notice line for one rule step (#903 Acceptance: the change is a notice in the weekly round)."""
    return f"Owner notice (#903, decided by rule): core limit {before} -> {after} ({why}); override = set max_core in config.toml"

def step(cur, last_at, now, free, wait_age, conflicts, merged, g):
    """Pure: -> (new limit, reason or None). free = free lanes, wait_age = seconds the oldest waiting ready core issue has waited (None = none waits),
    g = {min, max, wait_s, rate, step_s}. Out-of-range `cur` is pulled into the bounds first (not a step)."""
    cur = max(g["min"], min(g["max"], cur))
    if last_at is not None and now - last_at < g["step_s"]: return cur, None
    over = conflicts > 0 and merged == 0
    rate = float("inf") if over else (conflicts / merged if merged else 0.0)
    if rate > g["rate"]:
        if cur <= g["min"]: return cur, None
        why = (f"{conflicts} conflict rounds and no merged core PR" if over else f"{rate:.2f} conflict rounds per merged core PR") + f", above {g['rate']}"
        return cur - 1, "lowered: " + why
    if free > 0 and wait_age is not None and wait_age >= g["wait_s"] and cur < g["max"]:
        return cur + 1, f"raised: lanes free, core issues wait {wait_age // 60:.0f} min, {rate:.2f} conflict rounds per merged core PR (limit {g['rate']})"
    return cur, None

def _read(path):
    try: return json.loads(path.read_text(encoding="utf-8"))
    except Exception: return None

def limit(cfg, state):
    """Pure: -> (the core limit now, why). max_core in the config = the owner's override."""
    if cfg.get("max_core") is not None: return int(cfg["max_core"]), f"owner override (max_core {int(cfg['max_core'])})"
    lo, hi = bounds(cfg)
    try: return max(lo, min(hi, int((state or {})["limit"]))), (state or {}).get("reason") or ""
    except (KeyError, TypeError, ValueError): return hi, ""

def current(cfg, path):
    return limit(cfg, _read(path))[0]

def apply(cfg, path, now, free, wait_age, conflicts, merged):
    """One rule step; writes the state file only on a change (never with the override on). -> the state dict."""
    state = _read(path) or {}
    cur = limit(cfg, state)[0]
    if cfg.get("max_core") is not None: return {"limit": cur, "reason": "owner override"}
    lo, hi = bounds(cfg)
    new, why = step(cur, state.get("at"), now, free, wait_age, conflicts, merged,
                    {"min": lo, "max": hi, "wait_s": WAIT_S, "rate": float(cfg.get("core_conflict_rate", 1.0)), "step_s": STEP_S})
    if new == cur: return {"limit": cur, "at": state.get("at"), "reason": state.get("reason", "")}
    state = {"limit": new, "at": now, "reason": why}
    try: path.write_text(json.dumps(state), encoding="utf-8")
    except OSError: pass
    return state

def text(cfg, path):
    """The panel line part: 'core limit 5 (owner override)' / 'core limit 6 (rule: raised: ...)'."""
    n, why = limit(cfg, _read(path))
    if cfg.get("max_core") is not None: return f"core limit {n} (owner override)"
    return f"core limit {n} (rule" + (f": {why}" if why else ": unchanged since start") + ")"
