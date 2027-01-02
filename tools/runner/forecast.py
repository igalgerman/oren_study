"""#2875 ONE week forecast from MEASURED burn by cause. Replaces the unmeasured fit constant (burn_fit's b0) in the governor's daily and weekly view.
Inputs, both already kept: the week meter samples (.runs/usage_hist.jsonl `week`, `busy`) and the per-entity table (.runs/usage_by_entity.json,
real tokens of local sessions and of cloud runs that report them). The meter says HOW MUCH was burned in the last 24 h, the table says BY WHOM:
  causes   : work (workers, fixes, resolves, testers), review, control (orchestrator, inspector, inbox, executor and their sub-agents),
             owner (owner-task workers), background (headless calls, the governor agent), other (the owner's own sessions, not recorded),
             oneoff (the reviewer evaluation: it runs only after a reviewer change, so it is neither base nor lane burn)
  lane_h   = week-% per hour of work + review (it follows the number of lanes)
  base_h   = week-% per hour of everything else but oneoff (it goes on with 0 lanes). Of the owner's own use (other + unknown) it holds at most a
             normal day's points / 24 (owner_h): what is above a normal day is already kept by the busy-day points (view's `kept`), never twice.
#6488: the burn and the shares that split it always cover the same window. After a drop of the week % that window starts at the drop (the
table's `window` part); under MIN_HOURS of it the numbers are an 'estimate'.
  cost     = lane_h / average busy lanes (one busy lane-hour, its reviews and tests included)
Both views use these two numbers:  week at the reset = week now + (base_h + cost x lanes) x hours left;  today's lanes = (room per hour - base_h) / cost.
A window too thin to measure (young week, PC off) keeps the last good rates (.runs/gov_rates.json, up to 7 days), so the first day after the
weekly reset is planned on real numbers. Pure functions; file IO only in rates()."""
import json, os, re, time
import pc_down as PD
import limits as L
import owner_days as OD
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
SAVED = "gov_rates.json"
SPAN_S = 24 * 3600
MIN_HOURS, MIN_POINTS = 12.0, 3.0      # the meter reads whole points: under this the rate is noise
MIN_BUSY = 0.25                        # average busy lanes under this: a lane cost cannot be told apart
COST_MIN, COST_MAX = 0.02, 2.0
KEEP_S = 7 * 86400
CARRIED_S = 24 * 3600                  # #4036: a carried lane cost is trusted this long; then the stated safe default replaces it
DEFAULT_COST = 0.7                     # #4036: %/h per busy lane, the safe default (measured 12-13 Dec: 0.58-0.68); also the cap of a carried cost
TABLE_MAX_AGE = 2 * 3600
CONTROL = ("orchestrator", "inspector", "inbox", "executor")
WORK = ("worker", "fix", "tester", "resolve", "local", "local-run")
LANE_CAUSES = ("work", "review")

def cause_of(entity):
    """'#12 reviewer' -> review, 'orchestrator/sub:x' -> control, 'owner-task-9' -> owner, anything unattributed -> other."""
    e = re.sub(r"^#\d+\s+", "", str(entity or "")).split("/")[0].strip()
    if e in ("reviewer", "review", "approver"): return "review"
    if e in WORK: return "work"
    if e in CONTROL: return "control"
    if e.startswith("owner-task"): return "owner"
    if e in ("", "other", "merged", "owner-session"): return "other"
    if e == "reviewer-eval": return "oneoff"      # #6488
    return "background"

def _num(x): return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None

def unrecorded(sp):
    """pure (#6455): the share of the meter's burn this PC does not record (the owner's chats, another user), None = not known."""
    sp = sp or {}
    if not sp.get("calibrated") or not _num(sp.get("burn")) or _num(sp.get("unexplained")) is None: return None
    return min(1.0, sp["unexplained"] / sp["burn"])

def burned(hist, now, span=SPAN_S, gaps=()):
    """pure: -> (week points burned, hours covered, average busy lanes) of the last `span` s. A pair of samples where the meter dropped (the
    weekly reset) is left out; a gap (PC off) counts, the meter kept moving."""
    rows = sorted((h for h in hist or [] if isinstance(h, dict) and _num(h.get("at")) is not None and _num(h.get("week")) is not None
                   and now - span <= h["at"] <= now), key=lambda h: h["at"])
    d = L.last_drop(rows, now)      # #3778 only the samples since the last drop (the weekly reset): the old week's boost hours are not the new week's pace
    if d: rows = [h for h in rows if h["at"] >= d[0]]      # #6488: the same drop that starts the table's window; a 1-2 point wobble is none
    pts = hours = busy_h = 0.0
    for a, b in zip(rows, rows[1:]):
        dt = ((b["at"] - a["at"]) - PD.overlap(a["at"], b["at"], gaps)) / 3600; dw = b["week"] - a["week"]
        if dt <= 0 or dw < 0: continue
        pts += dw; hours += dt; busy_h += dt * (_num(a.get("busy")) or 0.0)
    return pts, hours, (busy_h / hours if hours else 0.0)

def cap_owner(base_h, by, normal):
    """pure (#6488): (base_h, owner_h) with at most a normal day of the owner's own use (other + unknown) in the base; normal None = nothing is capped."""
    own = (by or {}).get("other", 0.0) + (by or {}).get("unknown", 0.0)
    owner_h = own if normal is None else min(own, max(0.0, normal) / 24)      # above a normal day it is in `kept` already
    return base_h - (own - owner_h), owner_h

def measure(rows, hist, now, gaps=(), since=None, unseen=0.0, normal=None):
    """pure: usage table rows + samples -> the rates dict, or None when it cannot be measured (never a guess).
    #6488: with a `since` inside the last SPAN_S, `rows` and `unseen` must be those of the window since then.
    `normal` = the owner's points on a normal day (owner_days.normal_day), None = not known: nothing is capped."""
    fresh = since is not None and since > now - SPAN_S      # #6455: after a change only the new samples count, and 3 points are enough
    pts, hours, busy = burned(hist, now, span=now - since if fresh else SPAN_S, gaps=gaps)
    shares = {}
    for r in rows or []:
        p = _num(r.get("day_pct"))
        if p: shares[cause_of(r.get("entity"))] = shares.get(cause_of(r.get("entity")), 0.0) + p
    tot = sum(shares.values())
    if hours <= 0 or (not fresh and hours < MIN_HOURS) or pts < MIN_POINTS or tot <= 0 or busy < MIN_BUSY: return None
    total_h = pts / hours
    by = {c: round(total_h * p / tot * (1 - (unseen or 0.0)), 4) for c, p in sorted(shares.items(), key=lambda kv: -kv[1])}
    if unseen: by["unknown"] = round(total_h * unseen, 4)      # #6592: what this PC does not record is shown as unknown, never split over the known causes (so never worker cost, #6455)
    lane_h = sum(by.get(c, 0.0) for c in LANE_CAUSES)
    cost = min(COST_MAX, max(COST_MIN, lane_h / busy))
    once = by.get("oneoff", 0.0)      # #6488: a one-off run goes on neither with 0 lanes nor with more
    base_h, owner_h = cap_owner(total_h - lane_h - once, by, normal)
    return {"at": now, "total_h": total_h, "base_h": base_h, "owner_h": owner_h, "lane_h": lane_h, "cost": cost, "busy": busy,
            "by_cause": by, "hours": hours, "points": pts, "source": "estimate" if hours < MIN_HOURS else "measured"}

def _load(path):
    try: d = json.loads(Path(path).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def rates(hist, now, runs=None, save=True, cfg=None):
    """The rates the governor uses: measured now (and saved), else the last good ones (source 'carried'), else None. Never raises.
    #6455: a saved cost from before the epoch (limits.py: the week % fell, another plan, another double period) is not used as it is: 'estimate'."""
    try:
        runs = Path(runs or RUNS)
        t = _load(runs / "usage_by_entity.json")
        since, why = L.epoch(hist, now, cfg)
        double = L.double_end(cfg)
        if since is not None and now - since > KEEP_S: since, why = None, ""      # an old change: the costs learned after it are the ones in use
        part = t
        if since is not None and since > now - SPAN_S:      # #6488: only the shares of the window since the change, never the 24 h ones
            w = t.get("window")
            part = w if isinstance(w, dict) and abs((_num(w.get("since")) or 0) - since) < 1 else {}
        m = measure(part.get("rows"), hist, now, gaps=PD.load(runs), since=since, unseen=unrecorded(part.get("split")),
                    normal=OD.normal_day(OD.load(runs), cfg)) if now - (_num(t.get("at")) or 0) <= TABLE_MAX_AGE else None
        if m:
            m.update(k=L.five_ratio(hist, since, None), double_until=double)
            if save:
                try: runs.mkdir(exist_ok=True); (runs / SAVED).write_text(json.dumps(m), encoding="utf-8")
                except OSError: pass
            return m
        s = _load(runs / SAVED)
        good = _num(s.get("cost")) and _num(s.get("base_h")) is not None and 0 <= now - (_num(s.get("at")) or 0) <= KEEP_S
        other = good and double is not None and s.get("double_until") != double
        if good: s = {**s, "causes_unknown": True}      # #6592: the saved split is not of the burn now (the meter moved too little to split, or another window)
        if good and "owner_h" not in s:      # #6488: saved before the cap: capped here, before any factor
            base, own = cap_owner(s["base_h"], s.get("by_cause"), OD.normal_day(OD.load(runs), cfg))
            s = {**s, "base_h": base, "owner_h": own}
        if good and (other or (since is not None and s["at"] < since)):
            if why == "double period ended":      # the size of the change is known
                k = L.factor(cfg)
                cost, base, own = min(COST_MAX, s["cost"] * k), s["base_h"] * k, s["owner_h"] * k
            else:
                cost, base, own = max(s["cost"], DEFAULT_COST), s["base_h"], s["owner_h"]
            return {**s, "cost": cost, "base_h": base, "owner_h": own, "k": None, "source": "estimate"}
        if good:
            age = now - s["at"]       # #4036: the saved file only changes on a new measurement, so this is the age of the measurement
            return {**s, "cost": DEFAULT_COST if age > CARRIED_S else min(s["cost"], DEFAULT_COST), "source": "default" if age > CARRIED_S else "carried"}
        return None
    except Exception: return None

def scaled(r, base_scale=1.0, cost_scale=1.0):
    """pure: the rates with the governor agent's calibration factors applied (both 1.0 = as measured)."""
    if not r: return r
    own = {"owner_h": r["owner_h"] * base_scale} if "owner_h" in r else {}      # #6488: a part of base_h, scaled with it
    return {**r, **own, "base_h": r["base_h"] * base_scale, "cost": r["cost"] * cost_scale, "base_scale": base_scale, "cost_scale": cost_scale}

def project(week_pct, hours_left, base_h, cost, lanes):
    """pure: the week % at the reset with `lanes` busy lanes all the way."""
    return week_pct + (base_h + cost * lanes) * max(0.0, hours_left)

def view(week_pct, week_reset, now, r, target, kept=0.0):
    """pure: the ONE weekly view: {target, hours_left, budget_h, recent (the last 24 h pace goes on), no_lanes, lanes_that_fit, kept}. None without a reading or rates.
    kept = the owner's busy-day points still ahead (owner_days.py): they will be burned too, and are not the lanes' budget."""
    if week_pct is None or week_reset is None or week_reset <= now or not r: return None
    h = (week_reset - now) / 3600
    budget = max(0.0, target - week_pct - kept) / max(h, 0.5)
    return {"week_pct": week_pct, "target": target, "hours_left": h, "budget_h": budget, "base_h": r["base_h"], "cost": r["cost"],
            "recent": project(week_pct, h, r["base_h"], r["cost"], r.get("busy") or 0.0) + kept, "kept": kept,
            "no_lanes": project(week_pct, h, r["base_h"], r["cost"], 0) + kept,
            "lanes_that_fit": max(0.0, (budget - r["base_h"]) / r["cost"]), "source": r.get("source", "measured")}

def causes_line(r):
    """pure: 'control 0.23, review 0.12, work 0.09 %/h'; rates that were not measured now have no split: 'unknown (...)' (#6592)."""
    if r.get("causes_unknown"): return "unknown (no fresh measurement of the meter)"
    return", ".join(f"{c} {v:.2f}" for c, v in (r.get("by_cause") or {}).items()) + " %/h"

def line(v, r=None):
    """pure: the plain sentence of the view, the same in status, brief and log."""
    if not v: return "forecast: no measured burn yet"
    return (f"week {v['week_pct']:.0f}%, {v['hours_left']:.0f} h left: at the last day's pace it ends at {v['recent']:.0f}% (target {v['target']:.0f}%), with no lanes at "
            f"{v['no_lanes']:.0f}%; budget {v['budget_h']:.2f}%/h = base {v['base_h']:.2f} + {v['lanes_that_fit']:.1f} lanes x {v['cost']:.2f} ({v['source']})"
            + (f"; {v['kept']:.1f}% still kept for your busy days" if v.get("kept", 0) >= 0.05 else "")
            + (f"; burn by cause: {causes_line(r)}" if r and r.get("by_cause") else ""))
