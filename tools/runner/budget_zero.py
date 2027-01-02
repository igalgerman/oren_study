"""#3501 budget 0: the governor may set 0 workers for at most 1 hour (BRAKE_S, #4035; then no second 0 that Israel day: the same rule goes on and its 0 becomes the
floor worker, #5995, #6592) when the weekly allowance would run out before the reset, and
raises the count again by itself as soon as the forecast has room. Goal: the week lands at about 100 % right at the reset, not earlier, not left unused.
It changes the 1 Dec floor rule (#1516, #3289: at least 1 worker, 0 only as a brake of up to 1 hour or at the safety stop); #4035 restores the 1 h limit.
  forecast at the floor  f = week now + (base burn + cost x floor workers) x hours left + the owner's kept points   (forecast.project, the weekly view's own numbers)
  start a 0   : f > target + HYST            (the target is the one the lane plan uses: auto_week_goal - reserve)
  keep a 0    : while f > target             (so measuring noise does not flap it)
  restart     : the 0 ends when one worker for the rest of the week lands on the target:
                 H - T = (target - W - kept - base x H) / (cost x floor)  ->  until = reset - (H - T)
                 even 0 workers end over the target (room < 0): until = the weekly reset, and the text says reviews and control sessions alone use the rest.
A budget 0 is not a stop (stop keeps its own rules) and `gv["budget_zero"]` carries {until, forecast, target, enough, text}. It holds new starts (P0 and express too, they spend
the same allowance, filter_starts); runs already going finish; the canary probe, a tester wait of a run already going, the owner's own order (owner-now) and the automatic
undo of a broken deploy (the express bug issue of tester.tour_fail_actions, is_undo) go on. The under-use, SOS, starved-lanes, week-fill and over-cap alarms stay quiet meanwhile (quiet_counts,
extra_running, usage_alarms, week_fill). Pure functions, no IO, never raise."""
from __future__ import annotations
import forecast
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from shapes import BudgetZero, GovernorState

ON_SHARE = 0.45                 # #3541: worker off -> starts when the share (spare / one worker's cost for all hours left) reaches this
OFF_SHARE = 0.30                # #3541: worker on -> no new starts below this share (the gap is the hysteresis)
BRAKE_S = 3600                  # #4035 (owner: floor of 1 worker; 0 only for a brake of at most 1 h or a safety stop): a budget 0 holds at most this long; no second 0 that Israel day (after_brake, #5995, #6592)
KEEP_LABELS = ("canary", "owner-now")     # starts a budget 0 does not hold (a cheap probe; the owner's own order, owner work is never limited)

def next_day(now):
    """pure (#3993): epoch of the next Israel midnight: a budget 0 with some spare never lasts past it, the new day starts with a fresh share."""
    import israel_time
    il = israel_time.now_il(now)
    return now + 86400 - (il.hour * 3600 + il.minute * 60 + il.second)

def same_day(at, now):
    """pure (#3993): True when the earlier time `at` is on the same Israel day as `now` (a zero of an earlier day does not carry over)."""
    try: return at is not None and float(at) <= now < next_day(float(at))
    except (TypeError, ValueError): return False

def is_undo(c):
    """pure: the automatic undo of a broken deploy: the express P0 bug issue the post-deploy tour opens (tester.tour_fail_actions: its title, TESTER_MARK, the express label,
    which only the undo carries). A broken live site is never held for hours by the budget."""
    try:
        import tester
        return "express" in c.get("labels", []) and str(c.get("title") or "").startswith(tester.UNDO_TITLE) and tester.TESTER_MARK in str(c.get("body") or "")
    except Exception: return False

def forecast_at(gv: GovernorState, now, lanes) -> float | None:
    """pure: the week % at the reset with `lanes` workers all the way, from the decision's measured rates; None when it cannot be told."""
    try:
        r, W, reset = gv.get("rates"), gv.get("week_pct"), gv.get("week_reset")
        return None if not r or W is None or reset is None else forecast.project(float(W), max(0.0, (float(reset) - now) / 3600), r["base_h"], r["cost"], lanes) + float(gv.get("owner_kept") or 0.0)
    except (TypeError, ValueError, KeyError): return None

def share_of(gv: GovernorState, now, target, floor=1) -> tuple[float, float, float]:
    """pure: (share, spare, h) = how much of one worker's cost for all the hours left the week can pay (#3541).
    reserve = base burn x hours left + the owner's kept points; spare = target - week now - reserve; share = spare / (cost x floor x hours left)."""
    r, W, reset = gv["rates"], float(gv["week_pct"]), float(gv["week_reset"])      # type: ignore[arg-type]  # the callers (apply, gov_agent) check for None or catch the error
    h = max(0.0, (reset - now) / 3600)
    spare = target - W - float(gv.get("owner_kept") or 0.0) - r["base_h"] * h
    c = r["cost"] * floor * h
    return (spare / c if c > 0 else (1.0 if spare > 0 else 0.0)), spare, h

def restart(gv: GovernorState, now, target, floor=1, on=ON_SHARE) -> tuple[float, bool]:
    """pure: (until epoch, enough) = when the workers may start again: when the share (it grows as the hours left shrink, the spare does not change while no worker runs)
    reaches `on`. enough False = no spare at all: until = the weekly reset."""
    share, spare, h = share_of(gv, now, target, floor)
    reset, cost = float(gv["week_reset"]), gv["rates"]["cost"] * floor      # type: ignore[arg-type]  # the callers (apply, gov_agent) check for None or catch the error
    if spare <= 0 or cost <= 0: return reset, False
    return reset - min(h, spare / (on * cost)) * 3600, True

def stop_in(gv: GovernorState, now, target, floor=1, off=OFF_SHARE) -> float | None:
    """pure: hours a worker started now may run before the share falls to `off` (running burns spare); None when it cannot be told."""
    share, spare, h = share_of(gv, now, target, floor)
    cost = gv["rates"]["cost"] * floor
    if cost <= 0 or off >= 1: return None
    return max(0.0, (spare - off * cost * h) / (cost * (1 - off)))

def text_of(f, target, until, enough, share=None):
    """pure: the one sentence: why and until when (Israel time), the same in the status, the decision log and the panel."""
    import israel_time
    when = israel_time.fmt(until)[5:]
    if not enough:
        return (f"0 workers because the week budget is gone: even with 0 workers the week would end over its target (one worker would end at {f:.0f}%, target {target:.0f}%); "
                f"reviews and control sessions alone use the rest, so workers wait until the weekly reset {when}")
    sh = f" (a worker could run {share*100:.0f}% of the time)" if share is not None else ""
    return (f"worker off: the week budget cannot pay a worker nonstop until the reset (one worker would end at {f:.0f}%, target {target:.0f}%){sh}; "
            f"expected next start {when}, by itself")

def braked(mem, now):
    """pure (#4035): True when the 1 h brake is used up: a budget 0 has held since `mem["since"]` for BRAKE_S (or the cap was set earlier today: mem["capped"]), so after_brake sets the
    count (no second 0) until the next Israel midnight. mem ={"since", "capped"} from the last governor decision."""
    try:
        mem = mem or {}
        if same_day(mem.get("capped"), now): return True
        return mem.get("since") is not None and now - float(mem["since"]) >= BRAKE_S and same_day(mem["since"], now)
    except (TypeError, ValueError): return False

def readable(gv: GovernorState, now) -> bool:
    """pure: the week can be judged: measured rates, a week reading and a week that has not ended."""
    return bool(gv.get("rates") and gv.get("week_pct") is not None and gv.get("week_reset") and gv["week_reset"] > now)

def old_costs(gv: GovernorState, now) -> bool:
    """pure (#3993): True when this week has no measurement of its own yet: the base burn and the cost were measured before its start, or it is the week's first day
    and they are still an estimate. A base burn carried over the reset is a guess over all the hours of the week: it made a week 1% used look over budget."""
    try:
        r, start = gv["rates"], float(gv["week_reset"]) - 7 * 86400      # type: ignore[arg-type]  # a missing reset is caught below
        return r.get("source", "measured") != "measured" and (now - start < 86400 or float(r.get("at", start)) < start)      # type: ignore[union-attr]
    except (TypeError, ValueError, KeyError, AttributeError): return False

def pays(gv: GovernorState, now, target, floor, line) -> bool:
    """pure: THE one rule (#6592), before and after the brake: the week pays workers at this share `line` (>= 1 = nonstop). A carried cost (not measured, #3993)
    never switches workers off while there is spare; with costs from before this week (old_costs) only the meter counts: used + the owner's kept points. Needs readable(gv)."""
    if old_costs(gv, now): return float(gv["week_pct"]) + float(gv.get("owner_kept") or 0.0) < target      # type: ignore[arg-type]
    share, spare, _ = share_of(gv, now, target, floor)
    return spare > 0 and (share >= min(line, 1.0) or gv["rates"].get("source") in ("carried", "estimate"))      # type: ignore[index]

def after_brake(gv: GovernorState, now, target, floor=1, off=OFF_SHARE):
    """pure (#5995, #6592): (most lanes or None = no limit, why) once the 1 h brake is used up: the same rule as before it, for a worker that runs (share >= off),
    only its 0 becomes the floor. Without a usable forecast, keep the floor."""
    if readable(gv, now) and pays(gv, now, target, floor, off):
        return None, f"floor lifted after the budget 0 brake: the forecast has room (share {share_of(gv, now, target, floor)[0]:.2f})"
    return floor, "floor 1: the budget 0 brake (1 h) is used up, one worker runs until the forecast has room (no second 0 today)"

def apply(gv: GovernorState, now, target, prev_zero=False, floor=1, on=ON_SHARE, off=OFF_SHARE, mem=None) -> GovernorState:
    """pure: the governor decision -> the same with 0 lanes and `budget_zero` while the worker is off, else unchanged (an old `budget_zero` key is dropped).
    share >= 1: the normal rule. Worker off (prev_zero) and share >= on: start. Worker on and share < off: no new starts. In between: keep what it was.
    The 1 h brake used up today: after_brake decides. No spare: 0. No stop, no measured rates, no week reading or an ended week: unchanged (never a guess). Never raises."""
    try:
        if not isinstance(gv, dict): return gv
        out: GovernorState = {k: v for k, v in gv.items() if k != "budget_zero"}      # type: ignore[assignment, misc]
        if braked(mem, now):      # #4035 no second 0 today on EVERY path (the mark stays after a lift or a stop, #5995); only ever lowers the count of the earlier steps
            out["budget_zero_capped"] = (mem or {}).get("capped") or now
            if gv.get("stop"): return out      # the week stop keeps its own rule
            most, why = after_brake(gv, now, target, floor, off)
            lanes = int(out.get("lanes", floor))
            return {**out, "lanes": lanes if most is None else min(lanes, most), "why": f"{why}; {out.get('why', '')}"}
        if gv.get("stop") or not readable(gv, now): return out
        # #3993: a carried cost is not a measurement (it was 3x too high on 11-14 Dec): it never switches workers off on a share (pays); #4012: only a week with NO spare at all (spare <= 0, independent of the cost) still gets the weekly-reset zero.
        # A new week without a measured cost of its own (old_costs): the spare is a guess too, so only the meter decides.
        # Else a cost with source default (0.7/h assumed after a carried cost expires, not measured) can on purpose start a 1 h budget 0; then the floor worker runs.
        f = forecast_at(gv, now, floor)
        if f is None: return out
        share, spare, h = share_of(gv, now, target, floor)
        if pays(gv, now, target, floor, on if prev_zero else off):
            if old_costs(gv, now):
                if spare <= 0 or share < off: out["why"] = f"no 0 on an estimate alone: this week's costs are not measured yet; {out.get('why', '')}"
                return out
            if gv["rates"].get("source") in ("carried", "estimate"): return out
            sh = stop_in(gv, now, target, floor, off)
            if sh is not None and share < 1.0:
                import israel_time
                out["why"] = f"worker on (share {share:.2f}): no new starts after about {israel_time.fmt(now + sh * 3600)[5:]}; {out.get('why', '')}"
            return out
        until, enough = restart(gv, now, target, floor, on)
        if enough: until = min(until, next_day(now))      # #3993: a daily limit: used up today = off for today, tomorrow the share is fresh
        text = text_of(f, target, until, enough, share if enough else None)
        z: BudgetZero = {"until": until, "forecast": f, "target": target, "enough": enough, "text": text, "at": now, "share": share, "since": ((mem or {}).get("since") if same_day((mem or {}).get("since"), now) else None) or now}
        __import__("hygiene_flags").acted("budget_zero", key=z["since"])
        return {**out, "lanes": 0, "budget_zero": z, "rule": "budget zero", "why": f"budget zero: {text}; {gv.get('why', '')}"}
    except Exception: return gv

def held(gv: GovernorState | None, now) -> bool:
    """pure: True while the decision is a budget 0 whose end is still ahead."""
    try:
        z = (gv or {}).get("budget_zero")
        return bool(gv and z and int(gv.get("lanes", 1)) == 0 and not gv.get("stop") and float(z.get("until") or 0) > now)
    except (TypeError, ValueError, AttributeError): return False

def over(gv: GovernorState | None, now) -> bool:
    """pure: a budget 0 whose end has passed: that 0 is stale whatever the file's age (the pass recomputes; it may start the next 0 at once)."""
    try:
        z = (gv or {}).get("budget_zero")
        return bool(z and float(z.get("until") or 0) <= now)
    except (TypeError, ValueError, AttributeError): return False

def filter_starts(chosen, gv: GovernorState | None, tester=None, now=None):
    """pure: while a budget 0 holds, only a tester wait of a run already going, the canary probe and the owner's own order start (P0, express and the fast path wait too)."""
    if not (gv or {}).get("budget_zero") or (gv or {}).get("stop"): return chosen
    return [c for c in chosen if (tester and tester(c["number"])) or set(KEEP_LABELS) & set(c.get("labels", [])) or is_undo(c)]

def quiet_counts(counts, is_held):
    """pure: the SOS stall counts with ready work taken out while a budget 0 holds the workers on purpose (no stall, nobody to wake)."""
    return {**counts, "ready": 0, "raw": 0} if is_held else counts

def extra_running(running, is_held):
    """pure: lanes above `allowed` that are fine: while a budget 0 holds, every run already going (it finishes), else 0."""
    return max(0, int(running)) if is_held else 0
