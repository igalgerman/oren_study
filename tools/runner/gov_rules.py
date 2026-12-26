"""#2875 the governor's time-limited rules and runtime parameters (.runs/gov_rules.json). Everything here has an end, a reason and an author, is
shown by `governor.py status`, is applied as the LAST step of the governor pass (so it is obeyed) and is undone by removing it or letting it end.
Rules: `cap` (at most N lanes: slow down) and `boost` (at least N lanes: speed up). They gate only NEW starts of normal lanes: running work is never
stopped, express / fast-path slots and the queue order (owner orders first) are untouched, and no model or effort is ever changed.
Bounds: lanes inside governor_floor..governor_ceiling; a rule at most governor_cap_max_h (24 h); a boost never lifts a stop, the pace brake,
the ready-work / 5h limit or the owner's own cap. Parameters: PARAMS below, each inside its range, at most PARAM_MAX_H, then back to the default.
Authors: `owner` (an exact owner quote) beats `governor` (the agent). A governor rule or parameter ends at the weekly reset at the latest.
When the owner removes a governor rule or parameter, the agent cannot set that kind again until its old end (veto).
Pure functions; file IO only in load()/save()."""
from __future__ import annotations
import atomic_io as AW
import json, os, time
from pathlib import Path
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from shapes import GovernorRule, GovernorRules, GovernorState

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
NAME = "gov_rules.json"
KINDS = ("cap", "boost", "pause")
PAUSE_GRACE_S = 3600      # #4607: an ended pause stays in the file this long, so the overrun alarm can see it
OWNER, GOVERNOR = "owner", "governor"
PARAM_MAX_H = 48.0
SHARE_DEFAULTS = {"on_share": 0.45, "off_share": 0.30}      # #3543: only for the range check of the pair; the reader (config budget_on_share / budget_off_share) owns the real default
# name: (lowest, highest, what it does). The default lives with its reader (config.toml / the code), never here.
PARAMS = {
    "day_max": (8.0, 24.0, "the most one day may use, points of the week (default 18)"),
    "reserve": (0.0, 10.0, "points of the week kept free at the end (config auto_week_reserve)"),
    "step": (1.0, 4.0, "most lanes the count moves in one pass (default 2)"),
    "base_scale": (0.5, 2.0, "factor on the measured base burn, to calibrate the forecast (default 1)"),
    "cost_scale": (0.5, 2.0, "factor on the measured cost of a lane-hour (default 1)"),
    "margin_scale": (0.5, 2.0, "factor on the points kept for the owner's busy days (default 1): raise it when the history shows they use more"),
    "on_share": (0.05, 0.70, "#3543/#3994: share of the week's spare (one worker's cost for all hours left) at which a worker starts again after a budget 0 (default 0.45)"),
    "off_share": (0.03, 0.50, "#3543/#3994: share below which the running worker gets no new starts (default 0.30); always below on_share"),
    "orch_notes_minutes": (30.0, 90.0, "non-urgent notes to the orchestrator are batched this long: fewer wake-ups of a long session (config)"),
}

def load(runs=None) -> GovernorRules:
    try: d = json.loads((Path(runs or RUNS) / NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    d = d if isinstance(d, dict) else {}
    return {"rules": [r for r in d.get("rules") or [] if isinstance(r, dict)], "params": dict(d.get("params") or {}),      # type: ignore[misc]
            "vetoes": dict(d.get("vetoes") or {}), "next": int(d.get("next") or 1)}

def save(st: GovernorRules, runs=None) -> None:
    p = Path(runs or RUNS); p.mkdir(parents=True, exist_ok=True)
    AW.write_text(p / NAME, json.dumps(st))

def prune(st: GovernorRules, now) -> GovernorRules:
    """pure: drop what has ended."""
    return {**st, "rules": [r for r in st["rules"] if r.get("end", 0) + (PAUSE_GRACE_S if r.get("kind") == "pause" else 0) > now],
            "params": {k: v for k, v in st["params"].items() if k in PARAMS and v.get("end", 0) > now},
            "vetoes": {k: v for k, v in st["vetoes"].items() if v > now}}

def active(st: GovernorRules, now) -> list[GovernorRule]:
    return [r for r in st["rules"] if r.get("kind") in KINDS and r.get("start", 0) <= now < r.get("end", 0)]

def owner_boost(now, runs=None):
    """#5995: the lanes of the active owner boost rule, 0 = none (a boost by the governor agent does not count)."""
    return max((r["lanes"] for r in active(load(runs), now) if r["kind"] == "boost" and r.get("by") == OWNER), default=0)

def _end(now, hours, by, week_reset):
    end = now + hours * 3600
    return min(end, week_reset) if by == GOVERNOR and week_reset and week_reset > now else end

def add_rule(st, kind, lanes, hours, reason, by, now, week_reset=None, floor=1, ceiling=24, max_h=24.0, quote=""):
    """pure -> (new state, rule or None, text)."""
    st = prune(st, now)
    if kind not in KINDS: return st, None, f"refused: kind must be cap or boost, not {kind!r}"
    if by == OWNER and not quote.strip(): return st, None, "refused: an owner rule needs the exact owner words"
    if kind == "pause" and by != OWNER: return st, None, "refused: a pause (0 lanes) is the owner's choice only (#4607)"
    try:
        if float(lanes) != int(float(lanes)): return st, None, "refused: lanes must be a whole number"
        lanes = int(float(lanes)); hours = float(hours)
    except (TypeError, ValueError, OverflowError): return st, None, "refused: lanes and hours must be numbers"
    if kind == "pause" and lanes != 0: return st, None, "refused: a pause is 0 lanes"
    if kind != "pause" and not floor <= lanes <= ceiling: return st, None, f"refused: lanes must be between the floor {floor} and the ceiling {ceiling}"
    if not 0 < hours <= max_h: return st, None, f"refused: hours must be above 0 and at most {max_h:g}"
    if not str(reason or "").strip(): return st, None, "refused: a rule needs a reason"
    if by != OWNER and st["vetoes"].get(kind, 0) > now: return st, None, f"refused: the owner removed a {kind} rule; none again before its old end"
    r = {"id": st["next"], "kind": kind, "lanes": lanes, "start": now, "end": _end(now, hours, by, week_reset), "reason": " ".join(str(reason).split())[:160],
         "by": by, "quote": " ".join(quote.split())[:200]}
    keep = [x for x in st["rules"] if not (x.get("kind") == kind and x.get("by") == by)]      # one rule per kind and author: the new one replaces it
    return {**st, "rules": keep + [r], "next": st["next"] + 1}, r, f"applied: rule {r['id']} {kind} {lanes} lanes for {(r['end'] - now) / 3600:.1f} h"

def remove_rule(st, rid, by, now, quote=""):
    """pure -> (new state, ok, text). The owner removes anything (with their words); the agent only its own rules."""
    st = prune(st, now)
    r = next((x for x in st["rules"] if str(x.get("id")) == str(rid)), None)
    if not r: return st, False, f"refused: no active rule {rid}"
    if by != OWNER and r.get("by") == OWNER: return st, False, f"refused: rule {rid} is the owner's; only the owner removes it"
    if by == OWNER and not quote.strip(): return st, False, "refused: removing as the owner needs the exact owner words"
    vet = dict(st["vetoes"])
    if by == OWNER and r.get("by") == GOVERNOR: vet[r["kind"]] = r["end"]
    return {**st, "rules": [x for x in st["rules"] if x is not r], "vetoes": vet}, True, f"removed: rule {rid} ({r['kind']} {r['lanes']})"

def set_param(st, name, value, hours, reason, by, now, week_reset=None, quote=""):
    """pure -> (new state, ok, text)."""
    st = prune(st, now)
    if name not in PARAMS: return st, False, f"refused: unknown parameter {name!r} (known: {', '.join(PARAMS)})"
    lo, hi, _ = PARAMS[name]
    try: value = float(value); hours = float(hours)
    except (TypeError, ValueError): return st, False, "refused: value and hours must be numbers"
    if not lo <= value <= hi: return st, False, f"refused: {name} must be between {lo:g} and {hi:g}"
    if not 0 < hours <= PARAM_MAX_H: return st, False, f"refused: hours must be above 0 and at most {PARAM_MAX_H:g}"
    if not str(reason or "").strip(): return st, False, "refused: a change needs a reason"
    if by == OWNER and not quote.strip(): return st, False, "refused: an owner change needs the exact owner words"
    if by != OWNER and st["vetoes"].get(name, 0) > now: return st, False, f"refused: the owner undid {name}; not again before its old end"
    cur = st["params"].get(name)
    if by != OWNER and cur and cur.get("by") == OWNER: return st, False, f"refused: {name} was set by the owner"
    if name in SHARE_DEFAULTS:      # #3543: stop always below start, against the other dial as it stands now
        other = "off_share" if name == "on_share" else "on_share"
        ov = param(other, SHARE_DEFAULTS[other], now, st=st)
        if (name == "on_share" and value <= ov) or (name == "off_share" and ov <= value):
            return st, False, f"refused: the stop share must stay below the start share (now {other} = {ov:g})"
    v = {"value": value, "start": now, "end": _end(now, hours, by, week_reset), "reason": " ".join(str(reason).split())[:160], "by": by}
    return {**st, "params": {**st["params"], name: v}}, True, f"applied: {name} = {value:g} for {(v['end'] - now) / 3600:.1f} h"

def reset_param(st, name, by, now, quote=""):
    st = prune(st, now)
    cur = st["params"].get(name)
    if not cur: return st, False, f"refused: {name} is not changed now"
    if by != OWNER and cur.get("by") == OWNER: return st, False, f"refused: {name} was set by the owner"
    if by == OWNER and not quote.strip(): return st, False, "refused: undoing as the owner needs the exact owner words"
    vet = dict(st["vetoes"])
    if by == OWNER and cur.get("by") == GOVERNOR: vet[name] = cur["end"]
    return {**st, "params": {k: v for k, v in st["params"].items() if k != name}, "vetoes": vet}, True, f"back to the default: {name}"

def param(name, default, now=None, runs=None, st=None):
    """The value in force: the unexpired change inside its range, else `default`. Never raises."""
    try:
        now = time.time() if now is None else now
        v = (st or load(runs))["params"].get(name)
        if not v or not v.get("start", 0) <= now < v.get("end", 0): return default
        lo, hi, _ = PARAMS[name]
        return min(hi, max(lo, float(v["value"])))
    except Exception: return default

def shares(on, off, now=None, runs=None, st=None):
    """#3543: (start share, stop share) in force: the unexpired dials inside their range, else the given defaults; a crossed pair (stop not below start) -> both defaults. Never raises."""
    try:
        st = st or load(runs)
        a, b = param("on_share", on, now, st=st), param("off_share", off, now, st=st)
        return (a, b) if b < a else (on, off)
    except Exception: return on, off

def apply(gv: GovernorState, st: GovernorRules, now, floor=1, ceiling=24) -> GovernorState:
    """pure: the governor decision after every other step -> with the active rules obeyed. gv["gov_rules"] says which rules bind."""
    rs = active(st, now)
    if not rs or gv.get("stop"): return gv
    owner = {r["kind"] for r in rs if r.get("by") == OWNER}
    rs = [r for r in rs if r.get("by") == OWNER or not owner - {r["kind"]}]      # an owner rule of the other kind beats the governor's
    n = before = int(gv.get("lanes") or 0)
    used = []
    pauses = [r for r in rs if r["kind"] == "pause"]
    if pauses:      # #4607: the owner's timed 0 lanes beats every other rule; it ends by itself and the floor of 1 is back
        p = max(pauses, key=lambda r: r["end"])
        why = f"rule {p['id']} (owner: pause 0 lanes until the end, {p['reason']})"
        return {**gv, "lanes": 0, "rule": "governor rule", "gov_rules": why, "pause_until": p["end"], "why": f"{why}: {before} -> 0 lanes; {gv.get('why', '')}"}
    boosts = [r for r in rs if r["kind"] == "boost"]
    held_by_owner_cap = (gv.get("override") or {}).get("mode") in ("lanes", "save")
    if boosts and not gv.get("pace_brake"):
        b = max(boosts, key=lambda r: (r.get("by") == OWNER, r["lanes"]))
        if not (held_by_owner_cap and b.get("by") != OWNER):
            want = min(b["lanes"], ceiling, max(int(gv["n_hi"]), floor) if gv.get("n_hi") is not None else ceiling)     # #3289: the floor is applied after the n_hi clamp
            if want > n: n = want; used.append(b)
    caps = [r for r in rs if r["kind"] == "cap"]
    if caps:
        c = min(caps, key=lambda r: r["lanes"])
        want = max(c["lanes"], floor)
        if want < n: n = want; used.append(c)
    if n == before: return gv
    why = "; ".join(f"rule {r['id']} ({r['by']}: {r['kind']} {r['lanes']}, {r['reason']})" for r in used)
    return {**gv, "lanes": n, "rule": "governor rule", "gov_rules": why, "why": f"{why}: {before} -> {n} lanes; {gv.get('why', '')}"}

def lines(st: GovernorRules, now, fmt) -> list[str]:
    """pure: the status lines of every active rule and parameter. fmt(epoch) -> Israel time text."""
    st = prune(st, now)
    out = [f"  rule {r['id']}: {r['kind']} {r['lanes']} lanes, {fmt(r['start'])} to {fmt(r['end'])}, by {r['by']}: {r['reason']}" for r in active(st, now)]
    out += [f"  param {k} = {v['value']:g} until {fmt(v['end'])}, by {v['by']}: {v['reason']}" for k, v in sorted(st["params"].items())]
    return out

def pause_line(st: GovernorRules, now, fmt) -> str | None:
    """#4607 pure: the one startup-state line of an active pause (its end time), else None."""
    ps = [r for r in active(st, now) if r["kind"] == "pause"]
    if not ps: return None
    p = max(ps, key=lambda r: r["end"])
    return f"lane pause: 0 lanes until {fmt(p['end'])} ({p['reason']})"

def overrun(gv: GovernorState, st: GovernorRules, now) -> str | None:
    """#4607 pure: alarm text when a pause is past its end (within the grace hour) and the governor still allows 0 lanes, else None."""
    if gv.get("stop"): return None
    for r in st["rules"]:
        if r.get("kind") == "pause" and r["end"] <= now < r["end"] + PAUSE_GRACE_S and int(gv.get("lanes") or 0) == 0:
            return f"pause rule {r['id']} overran its end: still 0 lanes {int((now - r['end']) // 60)} min after it should have ended; floor 1 must be back"
    return None
