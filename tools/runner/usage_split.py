"""#1306 the week meter split by who burned it. No model calls, numbers and labels only (no project names, no text).
The week meter (usage_hist `week`) is the whole account. The last 24 h of its movement ("burn", points) is split into
  - system: every entity of usage_entities that is the system's own (control roles, their sub-agents, local worker windows, headless
    `claude -p` calls, cloud runs by run-minute proxy);
  - owner_pc: the owner's own other Claude sessions on this PC (entity 'other' and 'other/sub:*': a transcript no control prompt, name,
    tab or worktree claims);
  - unexplained: what the meter moved beyond both (use outside this PC, or not recorded). It is a LOWER bound.
Tokens -> points needs one factor K = units per week-point. No outside use is ever negative, so the typical day is a robust estimate (the max let one odd day set K): K = the MEDIAN of units/burn over the saved days (#2579; was the max) (.runs/usage_calib.json, last 21 days, days with burn >= MIN_BURN).
A K from fewer than MIN_DAYS days is "calibrating": the split then shows only shares of the recorded use. Config `usage_units_per_pct`
(> 0) overrides K. coverage(): the control roles that have a recorded session but no row in 24 h are named, so a hole is visible before the
unexplained part is trusted. Pure functions; file IO only in calibrate_file()/load()."""
import json, os, statistics, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
MIN_BURN = 2.0        # a day that moved the meter less than this teaches nothing about K
MIN_DAYS = 3          # days of samples before the unexplained part is shown as a number
KEEP_DAYS = 21
CONTROL = ("orchestrator", "inbox", "inspector", "executor")

def base(entity): return str(entity).split("/")[0]

def kind(entity):
    """pure: 'owner_pc' for an unattributed local session of the owner (entity 'other', 'other/sub:*'), else 'system'."""
    return "owner_pc" if base(entity) in ("other", "owner-session") else "system"      # #4829

def units_per_pct(samples, override=None):
    """pure: -> (K or None, days used). samples = {day: [units, burn]}. override > 0 wins (days = None)."""
    try:
        if override and float(override) > 0: return float(override), None
    except (TypeError, ValueError): pass
    ratios = [u / b for u, b in (v for v in (samples or {}).values() if isinstance(v, (list, tuple)) and len(v) == 2) if b >= MIN_BURN and u > 0]
    return (statistics.median(ratios) if ratios else None), len(ratios)      # #2579: the median, not the max (one low-outside-use day inflated K and the projection)

def add_sample(samples, day, units, burn, keep=KEEP_DAYS):
    """pure: the day's newest sample replaces the older one of the same day; only the last `keep` days stay; no burn = unchanged."""
    out = dict(samples or {})
    if burn is not None and units > 0: out[day] = [round(units, 3), round(burn, 3)]
    return {d: out[d] for d in sorted(out)[-keep:]}

def coverage(parts, known_roles):
    """pure: parts = [(entity, units, proxy)], known_roles = the control roles that have a recorded session (control_sessions.json).
    -> {control_missing: roles with a session but no use in 24 h, subagents, cloud, local: whether such use is in the numbers at all}."""
    seen = {base(e) for e, _, _ in parts}
    return {"control_missing": sorted(r for r in known_roles if r in CONTROL and r not in seen),
            "subagents": any("/sub:" in str(e) for e, _, _ in parts), "cloud": any(p for _, _, p in parts),
            "local": any(str(e).startswith("#") and str(e).endswith(" local") for e, _, _ in parts)}

def compute(parts, burn, k, days=None, known_roles=()):
    """pure: parts = [(entity, units, proxy)] of the last 24 h (units = tokens x model weight), burn = week points the meter moved in 24 h
    (None = unknown), k = units per point (None = no factor), days = samples behind k. -> the split dict: points for system / owner_pc /
    unexplained (None until calibrated), the shares of the recorded use, the coverage. A recorded part cannot exceed the meter: when it
    does (K too low today) both parts are scaled down to the burn, so the unexplained part is never negative."""
    us = sum(u for e, u, _ in parts if kind(e) == "system")
    up = sum(u for e, u, _ in parts if kind(e) == "owner_pc")
    tot = us + up
    out = {"burn": None if burn is None else round(burn, 2), "units_per_pct": k, "days": days, "calibrated": False,
           "system_share": round(100 * us / tot, 1) if tot else 0.0, "owner_pc_share": round(100 * up / tot, 1) if tot else 0.0,
           "system": None, "owner_pc": None, "unexplained": None, "coverage": coverage(parts, known_roles)}
    if burn is None or not k: return out
    s, p = us / k, up / k
    if s + p > burn > 0:
        f = burn / (s + p); s, p = s * f, p * f
    out.update(calibrated=days is None or days >= MIN_DAYS, system=round(s, 2), owner_pc=round(p, 2), unexplained=round(max(0.0, burn - s - p), 2))
    return out

def pct(x, burn): return f"{100 * x / burn:.0f}%" if burn else "-"

def sentence(sp):
    """pure: the split as one plain line for the usage screen, the pace alert and the usage alarms ('' when there is no split yet)."""
    if not sp: return ""
    cov = sp.get("coverage") or {}
    miss = f"; NOT RECORDED: {', '.join(cov['control_missing'])}" if cov.get("control_missing") else ""
    if sp.get("burn") is None:
        return f"Split of use: week meter unknown; recorded use is system {sp.get('system_share', 0):.0f}% / owner's other sessions on this PC {sp.get('owner_pc_share', 0):.0f}%{miss}"
    b = sp["burn"]
    if not sp.get("calibrated"):
        return (f"Split of the last 24 h ({b:.1f} week points): calibrating ({sp.get('days') or 0}/{MIN_DAYS} days), recorded use is system "
                f"{sp.get('system_share', 0):.0f}% / owner's other sessions on this PC {sp.get('owner_pc_share', 0):.0f}%, outside use not known yet{miss}")
    return (f"Split of the last 24 h ({b:.1f} week points): system {sp['system']:.1f} ({pct(sp['system'], b)}), owner's other sessions on this PC "
            f"{sp['owner_pc']:.1f} ({pct(sp['owner_pc'], b)}), outside this PC or not recorded {sp['unexplained']:.1f} ({pct(sp['unexplained'], b)}, at least){miss}")

def load(runs=None):
    """the split of the last table (.runs/usage_by_entity.json) or None."""
    try:
        d = json.loads((Path(runs or RUNS) / "usage_by_entity.json").read_text(encoding="utf-8"))
        return d.get("split") if isinstance(d, dict) else None
    except (OSError, ValueError): return None

def suffix(runs=None):
    """' (' + sentence + ')' for a message, '' when nothing is known; never raises."""
    try:
        s = sentence(load(runs))
        return f" [{s}]" if s else ""
    except Exception: return ""

def calibrate_file(day, units, burn, runs=None):
    """read .runs/usage_calib.json, add today's sample, write it back; -> the samples. Never raises."""
    p = Path(runs or RUNS) / "usage_calib.json"
    try: cur = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError): cur = {}
    new = add_sample(cur if isinstance(cur, dict) else {}, day, units, burn)
    try:
        p.parent.mkdir(exist_ok=True); p.write_text(json.dumps(new), encoding="utf-8")
    except OSError: pass
    return new
