"""#3501 budget 0: the governor may set 0 workers for hours (no 1 hour limit) when the weekly allowance would run out before the reset, and
raises the count again by itself as soon as the forecast has room. Goal: the week lands at about 100 % right at the reset, not earlier, not left unused.
It replaces the 1 Dec floor rule (#1516, #3289: at least 1 worker, 0 only as a brake of up to 1 hour or at the safety stop).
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
import forecast

HYST = 1.0                      # points of the week: a zero starts only above target + HYST
KEEP_LABELS = ("canary", "owner-now")     # starts a budget 0 does not hold (a cheap probe; the owner's own order, owner work is never limited)

def is_undo(c):
    """pure: the automatic undo of a broken deploy: the express P0 bug issue the post-deploy tour opens (tester.tour_fail_actions: its title, TESTER_MARK, the express label,
    which only the undo carries). A broken live site is never held for hours by the budget."""
    try:
        import tester
        return "express" in c.get("labels", []) and str(c.get("title") or "").startswith(tester.UNDO_TITLE) and tester.TESTER_MARK in str(c.get("body") or "")
    except Exception: return False

def forecast_at(gv, now, lanes):
    """pure: the week % at the reset with `lanes` workers all the way, from the decision's measured rates; None when it cannot be told."""
    try:
        r, W, reset = gv.get("rates"), gv.get("week_pct"), gv.get("week_reset")
        return None if not r or W is None or reset is None else forecast.project(float(W), max(0.0, (float(reset) - now) / 3600), r["base_h"], r["cost"], lanes) + float(gv.get("owner_kept") or 0.0)
    except (TypeError, ValueError, KeyError): return None

def restart(gv, now, target, floor=1):
    """pure: (until epoch, enough) = when the workers may start again. enough False = even 0 workers end over the target: until = the weekly reset."""
    r, W, reset = gv["rates"], float(gv["week_pct"]), float(gv["week_reset"])
    h = max(0.0, (reset - now) / 3600)
    room = target - W - float(gv.get("owner_kept") or 0.0) - r["base_h"] * h
    if room < 0 or r["cost"] * floor <= 0: return reset, False
    return reset - room / (r["cost"] * floor) * 3600, True

def text_of(f, target, until, enough):
    """pure: the one sentence: why and until when (Israel time), the same in the status, the decision log and the panel."""
    import israel_time
    when = israel_time.fmt(until)[5:]
    if not enough:
        return (f"0 workers because the week budget is gone: even with 0 workers the week would end over its target (one worker would end at {f:.0f}%, target {target:.0f}%); "
                f"reviews and control sessions alone use the rest, so workers wait until the weekly reset {when}")
    return (f"0 workers because the week budget would run out before the reset (one worker would end at {f:.0f}%, target {target:.0f}%); "
            f"expected restart {when}, by itself")

def apply(gv, now, target, prev_zero=False, floor=1, hyst=HYST):
    """pure: the governor decision -> the same with 0 lanes and `budget_zero` when the week would run out, else unchanged (an old `budget_zero` key is dropped).
    No stop, no measured rates, no week reading or an ended week: unchanged (never a guess). Never raises."""
    try:
        if not isinstance(gv, dict): return gv
        out = {k: v for k, v in gv.items() if k != "budget_zero"}
        if gv.get("stop") or not gv.get("rates") or gv.get("week_pct") is None or not gv.get("week_reset") or gv["week_reset"] <= now: return out
        f = forecast_at(gv, now, floor)
        if f is None: return out
        if not (f > target + (0.0 if prev_zero else hyst)): return out
        until, enough = restart(gv, now, target, floor)
        text = text_of(f, target, until, enough)
        z = {"until": until, "forecast": f, "target": target, "enough": enough, "text": text, "at": now}
        return {**out, "lanes": 0, "budget_zero": z, "rule": "budget zero", "why": f"budget zero: {text}; {gv.get('why', '')}"}
    except Exception: return gv

def held(gv, now):
    """pure: True while the decision is a budget 0 whose end is still ahead."""
    try:
        z = (gv or {}).get("budget_zero")
        return bool(z) and int((gv or {}).get("lanes", 1)) == 0 and not gv.get("stop") and float(z.get("until") or 0) > now
    except (TypeError, ValueError, AttributeError): return False

def over(gv, now):
    """pure: a budget 0 whose end has passed: that 0 is stale whatever the file's age (the pass recomputes; it may start the next 0 at once)."""
    try:
        z = (gv or {}).get("budget_zero")
        return bool(z) and float(z.get("until") or 0) <= now
    except (TypeError, ValueError, AttributeError): return False

def filter_starts(chosen, gv, tester=None, now=None):
    """pure: while a budget 0 holds, only a tester wait of a run already going, the canary probe and the owner's own order start (P0, express and the fast path wait too)."""
    if not (gv or {}).get("budget_zero") or (gv or {}).get("stop"): return chosen
    return [c for c in chosen if (tester and tester(c["number"])) or set(KEEP_LABELS) & set(c.get("labels", [])) or is_undo(c)]

def quiet_counts(counts, is_held):
    """pure: the SOS stall counts with ready work taken out while a budget 0 holds the workers on purpose (no stall, nobody to wake)."""
    return {**counts, "ready": 0, "raw": 0} if is_held else counts

def extra_running(running, is_held):
    """pure: lanes above `allowed` that are fine: while a budget 0 holds, every run already going (it finishes), else 0."""
    return max(0, int(running)) if is_held else 0
