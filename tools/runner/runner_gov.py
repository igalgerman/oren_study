"""Runner governor rules (#4912 split, plan move 6 #5738): how many lanes may run now: the stop and hold checks, burn fit, lane plan, the owner's override,
the week gate, the governor line texts and the core limit pass. Moved unchanged from runner.py; runner.py re-exports every name here (`from runner_gov import *`).
Names the tests patch on runner (and runner's own state, config and helpers: GOV, CFG, RUNS ...) are read through _R() at call time, so a fake set on runner reaches this code (test_runner_split.py checks it)."""
import json, sys
from datetime import datetime, timedelta
import budget_zero, core_limit, fast_path, limits

def _R(): return sys.modules["runner"]

__all__ = ['gov_is_stop', 'total_lanes', 'night_zero_held', 'pace_brake_held', 'pace_brake_over', 'gov_hold', 'GOV_FIX_FLOOR', '_ts', 'WASTED', 'gov_windows', 'MODEL_W', 'FIT_WINDOW_S', 'FIT_MIN_S', 'HIST_KEEP_S', 'weighted_lanes', '_wk', 'BURN_B_FLOOR', 'BURN_B_CEIL', '_BURN_LOGGED', 'burn_fit', 'lane_gate', 'eff_text', 'eff_fields', 'stale_reading', 'stale_why', 'end_free', 'reserve_at', 'plan_mode', 'plan_change', 'floor_now', 'lane_plan', 'new_week', 'governor', 'parse_for', 'override_make', 'governor_stamp_text', 'override_text', 'budget_shift', 'stalled_5h', 'week_gate', 'governor_text', 'zero_note', 'decision_line', 'WAIT_S', '_clock', '_one_more', 'wait_text', 'wait_step', 'core_text', 'core_waiting', 'core_limit_pass', 'budget_text', 'alarm_text', 'governor_now', 'lane_order', 'decide_lanes']

def gov_is_stop(gv, now=None):
    """#2594: ONE check for 'the governor says STOP now': stop set, fresh (< 15 min), and the 5h reset not passed (#269, #450). Pure."""
    now = _R().time.time() if now is None else now
    return bool(gv["stop"]) and now - gv["at"] < 15 * 60 and not (gv.get("reset") and gv["reset"] <= now)

def total_lanes():
    """#133: lanes in total = local + remote (replaces max_parallel). #239: remote = the governor's last count (.runs/governor.json, < 15 min old)."""
    try:
        gv = json.loads((_R().RUNS / "governor.json").read_text(encoding="utf-8"))
        if "lane_changed_at" in gv: return int(gv["lanes"])
        if _R().time.time() - gv["at"] < 15 * 60: return _R().LOCAL_LANES + (0 if gov_is_stop(gv) else int(gv["lanes"]))   # #269: a stop from before the 5h reset is over
        if night_zero_held(gv, _R().time.time()): return _R().LOCAL_LANES      # #1491: alarm text '(N lanes)' only: a stale night 0 is still 0, not the floor (the lane gate is governor_now)
    except Exception: pass
    return _R().LOCAL_LANES + (GOV_FIX_FLOOR() if _R().GOV["fix_inputs"] else _R().REMOTE_LANES)

def night_zero_held(gv, now, g=None):
    """Pure (#1491): True when the last governor decision `gv` (governor.json) was the night floor 0 (0 lanes, no stop) and it is still inside the
    night window (night_from-night_to Israel time), at most 12 h old. A stale file then still means 0, not the floor 1 (that made the watchdog start
    empty passes and the alarm say '1 lanes')."""
    g = {**_R().GOV, **(g or {})}
    try:
        if int(gv.get("lanes", 1)) != 0 or gv.get("stop") or not str(gv.get("rule", "")).startswith("night floor 0"): return False
        if not 0 <= now - float(gv["at"]) < 12 * 3600: return False
        import israel_time
        h = israel_time.now_il(now).hour
        return h >= g["night_from"] or h < g["night_to"]
    except Exception: return False

def pace_brake_held(gv, now):
    """Pure (#1516): True while the last governor decision is the pace brake (0 lanes, no stop) and its end `pace.brake_until` is still ahead."""
    try: return bool(gv.get("pace_brake")) and int(gv.get("lanes", 1)) == 0 and not gv.get("stop") and float((gv.get("pace") or {}).get("brake_until") or 0) > now
    except Exception: return False

def pace_brake_over(gv, now):
    """Pure (#1516 review): True when the governor decision is the pace brake and its end `pace.brake_until` has passed: that 0 is stale
    whatever the file's age (governor_now and watchdog.gov_stale drop it), so the brake never lasts past 1 h."""
    try: return bool(gv.get("pace_brake")) and float((gv.get("pace") or {}).get("brake_until") or 0) <= now
    except Exception: return False

def gov_hold(gv, now, g=None):
    """Pure (#1491): why the governor holds 0 lanes, for the no-progress alarm -> None, or {"rule": the real rule name, "resume": 'HH:MM' Israel or ''}.
    The night floor 0 ends at night_to at the latest (earlier when the budget allows); a week stop (hard / week_pct >= week_stop) has the weekly
    reset as 'MM-DD HH:MM'; a plain 5h stop has the 5h reset time when it has one."""
    g = {**_R().GOV, **(g or {})}
    try:
        if not gv or int(gv.get("lanes", 1)) != 0: return None
        import israel_time
        rule = str(gv.get("rule") or "")
        if rule.startswith("night floor 0"):
            if not night_zero_held(gv, now, g): return None
            h = israel_time.now_il(now); t = h.replace(hour=g["night_to"], minute=0, second=0, microsecond=0)
            if t <= h: t += timedelta(days=1)
            return {"rule": rule, "resume": f"{t:%H:%M}"}
        if budget_zero.held(gv, now):      # #3501: the week budget holds the workers until its own restart time (hours, no 1 h limit)
            return {"rule": rule, "resume": israel_time.fmt(gv["budget_zero"]["until"])[5:]}
        if gv.get("pace_brake") or rule.startswith("pace brake"):     # #1516: the pace brake ends at pace.brake_until (1 h at most)
            u = (gv.get("pace") or {}).get("brake_until")
            return {"rule": rule, "resume": israel_time.fmt(u)[-5:] if u and u > now else ""}
        W = gv.get("week_pct")
        if gv.get("stop") and (gv.get("hard") or (W is not None and float(W) >= g["week_stop"])):   # #1516 review: a week stop ends at the WEEKLY reset (days away: date + time), never the 5h one
            wr = gv.get("week_reset")
            return {"rule": rule or "week stop", "resume": israel_time.fmt(wr)[5:] if wr and wr > now else ""}
        if gv.get("stop") and not (gv.get("reset") and gv["reset"] <= now):
            return {"rule": rule or "stop", "resume": israel_time.fmt(gv["reset"])[-5:] if gv.get("reset") else ""}
        if gv.get("lane_changed_at") is not None:
            resume = gv.get("lane_hold_until") or gv.get("pause_until") or (gv.get("override") or {}).get("until")
            return {"rule": gv["lane_rule"], "resume": israel_time.fmt(resume)[5:] if resume and resume > now else ""}
        return {"rule": rule, "resume": ""} if rule else None
    except Exception: return None

def GOV_FIX_FLOOR():
    """#1220: a gap in governor samples (no or old governor.json) plans the floor (#704: never remote_lanes), not the config's remote_lanes."""
    return int(_R().CFG.get("governor_floor", 1))

def _ts(iso):
    try: return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except Exception: return None

WASTED = ("blocked", "ended", "retry")           # #245: a run that ended without a merged PR (stuck/stale/crash, closed elsewhere, transient)

def gov_windows(hist, events, now):
    """Pure (#245): usage samples [{at, pct, reset, lanes}] + stats events [{ts, event}] -> one dict per 5h window, oldest first:
    {reset, done, used (max %), lanes (avg), merged, wasted, eff = merged PRs per 10% used (None below 1%)}."""
    by = {}
    for h in hist:
        t = _ts(h.get("reset"))
        if t is not None: by.setdefault(round(t / 60) * 60, []).append(h)
    out = []
    for reset in sorted(by):
        s, start = by[reset], reset - 5 * 3600
        used = max(float(h.get("pct") or 0) for h in s)
        ln = [h["lanes"] for h in s if h.get("lanes") is not None]
        inw = [e for e in events if start <= e.get("ts", 0) < reset]
        merged = sum(e.get("event") == "merged" for e in inw)
        out.append({"reset": reset, "done": reset <= now, "used": used, "lanes": sum(ln) / len(ln) if ln else None,
                    "merged": merged, "wasted": sum(e.get("event") in WASTED for e in inw), "eff": merged / (used / 10) if used >= 1 else None})
    return out

MODEL_W = {"sonnet": 1.0, "opus": 2.0, "haiku": 0.05, "fable": 4.0}     # #709 priors (API price ratio, unverified)
FIT_WINDOW_S, FIT_MIN_S, HIST_KEEP_S = 6 * 3600, 2 * 3600, 8 * 24 * 3600

def weighted_lanes(models):
    """Pure (#709): {model: busy lanes} -> busy lanes weighted by the model priors."""
    return sum(MODEL_W.get(m, 1.0) * n for m, n in (models or {}).items())

def _wk(h):
    if h.get("week") is not None: return float(h["week"])
    for b in h.get("buckets") or []:
        if isinstance(b, dict) and b.get("kind") == "seven_day" and b.get("pct") is not None: return float(b["pct"])
    return None

BURN_B_FLOOR, BURN_B_CEIL = 0.02, 2.0
_BURN_LOGGED = set()                                                # #988: floor/ceiling logged once per kind (cleared when a fit is fine)

def burn_fit(hist, now, g=None):
    """Pure (#709): samples [{at, week, pct, reset, wlanes, ...}] -> {b, b0, k, fit} from the last 6 h by least squares.
    Per pair of passes: dWeek = b*wlanes*dt + b0*dt (b = week-% per weighted busy lane-hour, b0 = base burn %/h of owner chats and control
    sessions); k = 5h-% per week-% (through the origin, same 5h window only). Less than 2 h of data (or no variation in the lanes): the
    priors, fit False."""
    g = {**_R().GOV, **(g or {})}
    out = {"b": g["b"], "b0": g["b0"], "k": g["k"], "fit": False, "b_meas": None}
    s = sorted((h for h in hist or [] if now - FIT_WINDOW_S <= h.get("at", 0) <= now and _wk(h) is not None), key=lambda h: h["at"])
    for i in range(len(s) - 1, 0, -1):                          # #988: only the samples since the last weekly reset
        if _wk(s[i]) < _wk(s[i - 1]): s = s[i:]; break
    if len(s) < 3 or s[-1]["at"] - s[0]["at"] < FIT_MIN_S: return out
    if _wk(s[-1]) - _wk(s[0]) < _R().BURN_FIT_MIN_POINTS: return out  # #988: integer week % has not moved enough yet: the priors
    rows = []                                                   # (dt, wl*dt, dweek, d5h or None)
    for a, c in zip(s, s[1:]):
        dt = (c["at"] - a["at"]) / 3600; dw = _wk(c) - _wk(a)
        if dt <= 0 or dt > 1 or dw < 0: continue                # a gap, or the weekly reset
        wl = a.get("wlanes", 0) + (a.get("stages") or 0)         # the lanes busy after sample a drive the burn until c; #1654: a running review/test/resolve run is busy too (base burn = chats and control only)
        d5 = (c["pct"] - a["pct"]) if a.get("pct") is not None and c.get("pct") is not None and a.get("reset") == c.get("reset") else None
        rows.append((dt, wl * dt, dw, d5))
    sxx, sxz, szz = sum(r[1] ** 2 for r in rows), sum(r[1] * r[0] for r in rows), sum(r[0] ** 2 for r in rows)
    sxy, szy = sum(r[1] * r[2] for r in rows), sum(r[0] * r[2] for r in rows)
    det = sxx * szz - sxz ** 2
    if len(rows) < 3 or det <= 1e-9 * max(1.0, sxx * szz): return out        # no variation in the busy lanes: b and b0 cannot be told apart
    b, b0 = (sxy * szz - szy * sxz) / det, (sxx * szy - sxz * sxy) / det
    if b <= BURN_B_FLOOR:                                       # #1116: lanes do not move the burn: b stays the prior (lane cost), b0 is refitted alone with b = 0
        key = "floor"
        idle = [r for r in rows if r[1] == 0]                   # #1491: passes with no busy lane measure the real base burn; once >= 45 min of them exist the
        use = idle if sum(r[0] for r in idle) >= 0.75 else rows  # old lane burn still inside the 6 h window must not count as base burn (it held the night at 0)
        b0f = sum(r[2] for r in use) / sum(r[0] for r in use)   # #1256: sum(dw)/sum(dt)
        if key not in _BURN_LOGGED:
            _BURN_LOGGED.add(key); _R().log_line(f"burn_fit hit the {key} (b {b:.3f}): b stays the prior {out['b']}, b0 fitted alone {b0f:.2f}")
        if b0f > 0: out.update(b0=b0f, fit=True, b_meas=0.0)
        return out
    if b > BURN_B_CEIL:                                         # #988: a fit on the ceiling is noise: the priors, logged once
        if "ceiling" not in _BURN_LOGGED:
            _BURN_LOGGED.add("ceiling"); _R().log_line(f"burn_fit hit the ceiling (b {b:.3f}): using the priors b {out['b']} b0 {out['b0']}")
        return out
    out.update(b=b, b0=max(0.0, b0), fit=True, b_meas=b)
    kk = [(r[2], r[3]) for r in rows if r[3] is not None and r[2] > 0 and r[3] >= 0]
    if kk and sum(w * w for w, _ in kk) > 0: out["k"] = max(1.0, sum(w * d for w, d in kk) / sum(w * w for w, _ in kk))
    return out

def lane_gate(proposed, prev, wins):
    """Pure (#245): -> (lanes, reason or None). More lanes than now only while the last finished window's efficiency did not drop
    when its lanes went up (review/merge is the bottleneck then: more lanes only burn usage)."""
    if prev is None or proposed <= prev: return proposed, None
    done = [w for w in wins if w["done"] and w["eff"] is not None and w["lanes"] is not None]
    if len(done) >= 2:
        a, b = done[-2], done[-1]
        if b["lanes"] > a["lanes"] and b["eff"] < a["eff"]:
            return prev, (f"hold {prev}: efficiency {a['eff']:.2f} -> {b['eff']:.2f} merged/10% while lanes {a['lanes']:.0f} -> {b['lanes']:.0f}")
    return proposed, None

def eff_text(wins):
    """#245: ' · efficiency E merged/10% (last L) · wasted W (last V)' for the current window (and the last finished one); '' without data."""
    if not wins: return ""
    cur = None if wins[-1]["done"] else wins[-1]
    last = next((w for w in reversed(wins) if w["done"]), None)
    main, other = (cur, last) if cur else (last, None)
    f = lambda w: "-" if w["eff"] is None else f"{w['eff']:.2f}"
    s = f" · efficiency {f(main)}" + (" merged/10%" if main["eff"] is not None else "") + (f" (last {f(other)})" if other else "")
    return s + f" · wasted {main['wasted']}" + (f" (last {other['wasted']})" if other else "")

def eff_fields(wins):
    """#245: governor.json fields: eff/wasted of the current window (the panel text shows the last finished one, eff_text)."""
    cur = wins[-1] if wins and not wins[-1]["done"] else None
    return {"eff": cur and cur["eff"], "wasted": cur["wasted"] if cur else 0}

def stale_reading(usage, hist, now, g):
    """Pure (#704): True when the usage reading cannot be trusted: no/old file (older than stale_s), or the 5h value unchanged for frozen_s
    while lanes are busy and the week < 99. `read_at` (last time a value changed, written by the panel) when the file has it, else the
    samples in usage_hist. A missing five_h bucket is NOT stale."""
    at = _ts((usage or {}).get("at"))
    if not usage or at is None or now - at > g["stale_s"]: return True
    if usage.get("five_h_pct") is None: return False
    try:
        if usage.get("week_pct") is not None and float(usage["week_pct"]) >= 99: return False
    except (TypeError, ValueError): pass
    recent = [h for h in (hist or []) if now - h.get("at", 0) <= g["frozen_s"] + 3600]
    busy = bool(recent) and all(h.get("busy", 0) > 0 for h in recent if now - h.get("at", 0) <= g["frozen_s"])
    ra = _ts(usage.get("read_at"))
    if ra is not None: return busy and now - ra >= g["frozen_s"]
    since = None
    for h in sorted(recent, key=lambda h: h["at"], reverse=True):      # newest first: how long has the value been the same?
        if h.get("pct") != float(usage["five_h_pct"]) or h.get("reset") != usage.get("five_h_reset"): break
        since = h["at"]
    return busy and since is not None and now - since >= g["frozen_s"]

def stale_why(usage, now, g):
    """Pure (#4171): WHICH source stopped when stale_reading() is True, in one sentence with the restart. `read_at` moves only when a number changes, `checked_at` on every good read:
    - no file / an old write time (`at`, or `checked_at` when it is the newer): the READER (panel mod oren-lanes) stopped. Restart: open the panel; the runner asks for a new read (.runs/usage_reread.request).
    - the reader is alive (a fresh checked_at) but the 5h number has not changed for frozen_s while lanes are busy: the SOURCE of the number is stuck, not the reader. Restart: refresh the usage in the panel (or re-login to Claude)."""
    u = usage if isinstance(usage, dict) else {}
    at, ck = _ts(u.get("at")), _ts(u.get("checked_at"))
    newest = max([t for t in (at, ck) if t is not None], default=None)
    if not u or newest is None or now - newest > g["stale_s"]:
        return "the reader stopped (usage.json is missing or older than %d min); restart: open the panel (oren-lanes), the runner asks it to read again" % (g["stale_s"] // 60)
    ra = _ts(u.get("read_at"))
    since = f" since {_R().time.strftime('%H:%M', _R().time.localtime(ra))}" if ra is not None else ""
    return f"the reader works (checked lately) but the 5h number has not changed{since} while lanes are busy: the usage source is stuck; restart: refresh the usage in the panel or log in to Claude again"

def end_free(g, week_reset, now):
    """#2875 (owner 8 Dec: 100 % is the must goal): in the last `end_free_h` hours before the weekly reset nothing holds the week below 100 %."""
    h = float(g.get("end_free_h") or 0)
    return bool(h and week_reset is not None and 0 < week_reset - now <= h * 3600)

def reserve_at(H, g):
    """Pure (#705): R(H), the owner's reserve %: full until `release_h` hours before the week reset, then released linearly to 0 at 1 h."""
    rh = g["release_h"]
    return g["reserve"] if H >= rh else g["reserve"] * max(0.0, H - 1) / max(1.0, rh - 1)

def plan_mode(usage):
    """Pure (#705): '5h+week' | 'week-only' (| 'none') from the bucket kinds in usage.json (`buckets: [{kind, pct, reset}]`, #706; else the old fields)."""
    u = usage or {}
    if u.get("buckets") is not None:
        kinds = {b.get("kind") for b in u["buckets"] if isinstance(b, dict)}
        return "5h+week" if {"five_hour", "seven_day"} <= kinds else "week-only" if "seven_day" in kinds else "none"
    return "5h+week" if u.get("five_h_pct") is not None else "week-only" if u.get("week_pct") is not None else "none"

def plan_change(prev_mode, mode):
    """Pure (#705): the ONE log line for a change of the bucket kinds, else None."""
    return f"plan changed: {prev_mode} -> {mode}" if prev_mode and mode and prev_mode != mode and "none" not in (prev_mode, mode) else None

def floor_now(g, need, now=None):
    """Pure (#1516): the floor is g["floor"] (1) day AND night. The night floor 0 of #1260 is gone; 0 lanes only as the pace brake (pace.py: more than
    7 points ahead, at most 1 hour at a time) or at the safety stop (week hard stops are separate). need / now are kept for the callers."""
    return g["floor"]

def lane_plan(W, H, F, h5, L, Q, prev, g, now=None):
    """Pure (#705): -> (n, parts). W week %, H hours to the week reset, F/h5 5h % and hours to its reset (None = no 5h bucket), L busy lanes,
    Q ready issues (None = unknown), prev = last lane count. need = week-% per hour still to burn; N_week = lanes that burn it;
    N_5h = a cap from the 5h window (never a goal); N_hi = min(L + Q, N_5h, ceiling); N_lo = the floor (2) while work is ready, whatever
    the need (#1138: a negative need means the base burn alone is over the budget; stopping lanes does not lower it), and N_hi >= N_lo;
    ready unknown: 1 while there is budget."""
    b, H = g["b"], max(H, 0.05)
    R = reserve_at(H, g); C = 99 - R
    need = (C - W - b * L * g["tail_h"]) / H - g["b0"]
    n_week = need / b
    n_5h = float("inf") if F is None else max(0.0, (g["cap_5h"] - F) / (g["k"] * b * max(h5, 0.05)))
    n_hi = min(L + Q if Q is not None and not g.get("budget_only") else g["ceiling"], n_5h, g["ceiling"])
    n_lo = floor_now(g, need, now) if Q else (1 if need > 0 and Q is None else 0)           # #1138: the owner's floor while work is ready
    n_hi = max(n_hi, n_lo)
    n_hi_week = max(min(L + Q if Q is not None and not g.get("budget_only") else g["ceiling"], g["ceiling"]), n_lo)      # #6455: the week's own ceiling, without the 5h cap
    raw = max(float(n_lo), min(n_week, n_hi))
    n = prev if prev is not None and abs(raw - prev) < g["hyst"] else int(round(raw))
    if prev is not None: n = max(prev - g["step"], min(prev + g["step"], n))
    n = max(n_lo, min(n, int(n_hi)))
    return n, {"n_lo": n_lo, "need": need, "n_week": n_week, "n_hi": n_hi, "n_hi_week": n_hi_week, "n_lo": n_lo, "reserve": R, "c": C, "n_5h": n_5h}

def new_week(prev_week_reset, usage_week_reset, now):
    """Pure (#3740): True when the previous decision belongs to the OLD week: its weekly reset time has passed, or the reading's reset time jumped about a week ahead of it.
    Then no lane count is carried over (governor(), cost_step()). Unknown previous reset time = False (nothing to compare)."""
    if prev_week_reset is None: return False
    return prev_week_reset <= now or (usage_week_reset is not None and usage_week_reset > prev_week_reset + 86400)

def governor(usage, hist, now, g=None, prev=None, wins=None, stale_since=None, busy=0, ready=None, prev_week_reset=None):
    """Pure (#239, #705): usage.json dict (or None) + samples + now -> {lanes, stop, pct, projected, reset, week_pct, week_reset, need, n_hi, mode, why}.
    #705 lane_plan: lanes follow the remaining week budget evenly (W, hours to the reset, busy lanes `busy`, ready issues `ready`), bounded by the
    5h cap when a 5h bucket exists (week-only: no 5h cap, no 5h stop); the 5h stop (pct >= stop) and #698 week stop (week >= week_stop) stay;
    #704 stale reading -> hold prev for hold_s from `stale_since` (returned in the dict, pass it back), then N_lo
    (1 while the week is below week_stop, else 0); never the config remote_lanes.
    #3740: `prev_week_reset` = the reset time of the previous decision. When it is over (new_week) no count is carried over: the first pass of the new week
    plans from the even pace (prev None) and a missing / stale reading gives the floor, never the old count; an old-week reading whose reset time has passed
    never allows more than the floor and never raises the count."""
    g = {**_R().GOV, **burn_fit(hist, now, g), **(g or {})}      # #709: fitted b, b0, k (priors with < 2 h of data)
    if usage and usage.get("buckets") is not None:           # #706 shape -> the old fields
        bk = {b.get("kind"): b for b in usage["buckets"] if isinstance(b, dict)}
        usage = {**usage, "five_h_pct": (bk.get("five_hour") or {}).get("pct"), "five_h_reset": (bk.get("five_hour") or {}).get("reset"),
                 "week_pct": (bk.get("seven_day") or {}).get("pct"), "week_reset": (bk.get("seven_day") or {}).get("reset")}
    newwk = new_week(prev_week_reset, _ts((usage or {}).get("week_reset")) if isinstance(usage, dict) else None, now)
    prev0 = prev                                             # the count as given (an old-week reading may only lower it)
    if newwk: prev = None                                    # #3740: the old week's count is not carried over
    if stale_reading(usage, hist, now, g):
        since = stale_since or now
        wk = None
        try:
            if usage and usage.get("week_pct") is not None and (_ts(usage.get("week_reset")) or now + 1) > now: wk = float(usage["week_pct"])
        except (TypeError, ValueError): pass
        n_lo = 0 if wk is not None and wk >= g["week_stop"] else 1
        holding = prev is not None and now - since < g["hold_s"]
        n_lo_cap = n_lo
        if newwk or (isinstance(usage, dict) and (_ts(usage.get("week_reset")) or now + 1) <= now): holding, n_lo_cap = False, min(n_lo, g["floor"])      # #3740: a reading from before the weekly reset holds nothing
        gv = {"lanes": prev if holding else n_lo_cap, "stop": n_lo == 0, "pct": None, "projected": None, "reset": None, "week_projected": None,
              "week_pct": wk, "stale_since": since, "stale_why": stale_why(usage, now, g), "why": "stale reading: hold" if holding else "stale reading: floor"}
        return _R().no_reading(gv, g)
    mode = _R().plan_mode(usage)
    wk, wreset = usage.get("week_pct"), _ts(usage.get("week_reset"))
    if wk is None or wreset is None or wreset <= now:       # no usable week reading: hold the last count (floor 1), never the config
        lanes = prev if prev is not None else 1
        if newwk or (wreset is not None and wreset <= now):  # #3740: a reading from before the weekly reset (or a new week with no reset time) never holds or raises the count: at most the floor
            lanes = g["floor"] if prev0 is None or wreset is None else min(prev0, g["floor"])
        gv = {"lanes": lanes, "stop": False, "pct": None, "projected": None, "reset": None, "week_projected": None, "mode": mode,
              "week_pct": None if wk is None else float(wk), "why": "no week usage: hold"}
        return _R().no_reading(gv, g)
    wk = float(wk); H = (wreset - now) / 3600
    pct = reset = None; h5 = None
    if mode == "5h+week":
        pct = float(usage["five_h_pct"]); reset = _ts(usage.get("five_h_reset")) or now
        fresh = reset < now                                  # #269: the reset is past -> a new 5h window until the panel writes a new number
        if fresh:
            pct = 0.0
            while reset <= now: reset += 5 * 3600
        h5 = max(0.0, (reset - now) / 3600)
    lanes, parts = lane_plan(wk, H, pct, h5, busy, ready, None if g.get("budget_only") else prev, g, now)
    lanes, held = lane_gate(lanes, prev, wins or [])     # #245: add lanes only while efficiency holds
    if lanes < parts["n_lo"]: lanes, held = parts["n_lo"], None      # #1138: the efficiency hold never goes under the floor
    pace = "behind pace" if round(parts["n_week"]) >= busy else "ahead of pace"
    left = parts["need"] + g["b0"]                       # week-% per hour the budget allows in all (lanes + base burn)
    need_s = (f"need {parts['need']:.1f}%/h" if parts["need"] > 0 else      # #1138: never 'need 0.0%/h' for a negative need
              f"base burn {g['b0']:.2f}%/h alone is over the {max(0.0, left):.2f}%/h budget")
    why = (f"week {wk:.0f}%, {pace} ({need_s}), " + (f"{ready} ready, " if ready is not None else "") + f"reserve {parts['reserve']:.0f}%")
    if held: why += "; " + held
    stop = pct is not None and pct >= g["stop"]
    if stop: why = f"5h {pct:.0f}% >= {g['stop']:.0f}%: no new run"
    if mode == "5h+week" and fresh: why += "; new 5h window"
    if wk >= (100 if end_free(g, wreset, now) else g["week_stop"]):
        stop = True; why = f"week {wk:.0f}% >= {g['week_stop']:.0f}%: no new run until the weekly reset"   # #698 week hard stop
    p, shift = budget_shift(parts["need"], g["b"], parts["n_hi"])
    rule = ("stop" if stop else "efficiency hold" if held else "floor 2 (ready work)" if lanes <= parts["n_lo"] and parts["n_lo"] > 0 and parts["n_week"] < parts["n_lo"]
            else "night floor 0 (over the week budget)" if ready and parts["n_lo"] == 0 and lanes == 0
            else "ready/5h cap" if parts["n_week"] > parts["n_hi"] else "week pace")
    rule = rule.replace("floor 2", f"floor {parts['n_lo']}")
    gv = {"lanes": lanes, "stop": stop, "pct": pct, "reset": reset, "mode": mode, "rule": rule, "hours": H, "budget_h": left, "p": p, "shift": shift, "need": parts["need"], "n_hi": parts["n_hi"], "n_hi_week": parts["n_hi_week"], "n_lo": parts["n_lo"], "n_week": parts["n_week"],
          "reserve": parts["reserve"], "c": parts["c"], "ready": ready, "b": g["b"], "b0": g["b0"], "k": g["k"], "fit": g["fit"] if "fit" in g else False, "target": g["cap_5h"], "week_pct": wk, "week_reset": wreset, "why": why, "now": now,
          "burn_b": g.get("b_meas"),
          "projected": None if pct is None else pct + g["k"] * g["b"] * max(lanes, busy) * h5,
          "week_projected": None, "week_slope": None}
    try:
        import pace as _pace
        gv["week_projected"], gv["week_slope"] = _pace.slope_projection(hist, wk, wreset, now)      # #1654/#2579: a slope over the configured window (usage_slope_h, 8 h), never the 6 h fit; None = no slope yet
        gv["week_slope"] = gv["week_slope"] or None
    except Exception: pass
    return week_gate(gv, g, stalled_5h(usage, hist) if mode == "5h+week" else False)

def parse_for(txt):
    """Pure (#712): '3h' / '90m' / '2' (hours) -> seconds; anything else -> None."""
    import re
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([hm]?)", str(txt or "").strip().lower())
    return None if not m or float(m.group(1)) <= 0 else float(m.group(1)) * (60 if m.group(2) == "m" else 3600)

def override_make(mode, now, dur_s=3 * 3600, until_reset=False, until_merged=None):
    """Pure (#712): the .runs/override.json record for `fast|normal|save|<N>`; None for a bad mode. lanes N = an int >= 0."""
    mode = str(mode).strip().lower()
    if mode in ("fast", "normal", "save"): ov = {"mode": mode}
    elif mode.isdigit(): ov = {"mode": "lanes", "n": int(mode)}
    else: return None
    if until_merged: return {**ov, "set": now, "until": None, "until_reset": False, "until_merged": [int(n) for n in until_merged]}   # #2358: ends when these issues are closed
    return {**ov, "set": now, "until": None if until_reset else now + (dur_s or 3 * 3600), "until_reset": bool(until_reset)}

def governor_stamp_text():
    """#2461: ' · governor <commit> loaded HH:MM' for the state line (the watchdog hot-reloads modules: this says which copy decides); '' on any error."""
    try:
        import governor as GL; return " · " + GL.stamp()
    except Exception: return ""

LANE_CHANGE_S = 30 * 60


def lane_order(now, week_reset, previous_reset=None):
    """Read the newest active owner order across the supported order formats."""
    import ci_gate
    import gov_rules
    import pace

    R = _R()
    orders = gov_rules.owner_orders(gov_rules.load(R.RUNS), now)
    ov = R._read_json("override.json")
    if ov.get("mode") in ("normal", "save", "fast", "lanes"):
        try:
            issued = float(ov.get("set") or 0)
            until = ov.get("until")
            if ov.get("until_reset"):
                until = float(week_reset) if week_reset is not None else None
                if previous_reset is not None and issued < float(previous_reset):
                    until = float(previous_reset)
                if week_reset is not None and issued and issued < pace.week_start(float(week_reset)):
                    until = now
            active = (until is None or now < float(until)) and issued <= now
            if ov.get("until_merged"):
                closed = R._read_json("ci_signals.json").get("closed") or {}
                active = active and not ci_gate.merged_done(ov, lambda n: "CLOSED" if closed.get(str(n)) else None)
            if active:
                if ov["mode"] == "lanes":
                    int(ov["n"])
                orders.insert(0, ov)
        except (KeyError, TypeError, ValueError):
            pass
    return max(orders, key=lambda o: (float(o.get("set") or 0), o.get("rule_id", 0)), default={})


def decide_lanes(budget, previous, order, now):
    """Apply the owner limit and persist the last actual count change."""
    ceiling = int(_R().GOV["ceiling"])
    budget_count = 0 if budget.get("stop") else int(budget["lanes"])
    mode = order.get("mode")
    old_order = previous.get("lane_order") or {}
    changed_order = order != old_order
    new_order = changed_order and order and float(order.get("set") or 0) >= float(old_order.get("set") or 0)
    if mode == "lanes":
        owner_count = max(0, int(order["n"]))
    elif mode == "save":
        owner_count = previous.get("owner_lanes") if not changed_order else None
        if owner_count is None:
            owner_count = max(_R().GOV["floor"], round(0.6 * (budget.get("n_week") or budget_count)))
    else:
        owner_count = ceiling
    wanted = min(owner_count, budget_count)
    limit = "owner order" if order and mode != "normal" else "configured ceiling"
    reason = f"{limit} allows {owner_count}, budget pace allows {budget_count}"
    changed_at = previous.get("lane_changed_at")
    prior = previous.get("lanes")
    idle_zero = (prior == 0 and wanted > 0 and previous.get("owner_lanes") != 0
                 and not any(previous.get(k) for k in ("stop", "pace_brake", "budget_zero", "lane_hold_until")))
    hold_until = None
    if (changed_at is not None and prior != wanted and now - changed_at < LANE_CHANGE_S
            and not new_order and not idle_zero and not budget.get("stop")
            and not (wanted < (prior or 0) and (budget.get("auto") or {}).get("binding") == "5h")):      # #6455: no hold over the 5h cut
        wanted = prior
        hold_until = changed_at + LANE_CHANGE_S
        reason = "30-minute hold, " + reason
    if wanted != prior or changed_at is None:
        changed_at = now
    out = {**budget, "lanes": wanted, "formula_lanes": budget_count,
           "lane_rule": reason, "lane_changed_at": changed_at, "lane_order": order, "owner_lanes": owner_count}
    if wanted > 0 and out.get("budget_zero"):
        out["budget_proposal_zero"] = out.pop("budget_zero")
    if hold_until is not None:
        out["lane_hold_until"] = hold_until
    if order:
        out["override"] = order
    if order.get("pause"):
        out["pause_until"] = order["until"]
    return out


def override_text(o):
    """'FAST until 14:05' / 'lanes 4 until reset' (panel + governor line)."""
    name = f"lanes {o.get('n')}" if o.get("mode") == "lanes" else str(o.get("mode")).upper()
    if o.get("until_merged"):
        return name + " until " + ", ".join(f"#{n}" for n in o["until_merged"]) + " close"
    until = "reset" if o.get("until_reset") else f"{datetime.fromtimestamp(o['until']).astimezone():%H:%M}" if o.get("until") else "?"
    return f"{name} until {until}"

def budget_shift(need, b, n_hi):
    """Pure (#711): budget pressure p = need / (b * N_hi) and the shift for workers above the floors: +1 when p > 1 (more budget than the
    lanes can burn), else 0. A tight budget (p < 1) only lowers the lane count (N_week); there is no -1, nothing is ever made cheaper."""
    try: p = need / (b * n_hi)
    except (TypeError, ZeroDivisionError): return None, 0
    return p, (1 if p > 1 else 0)

def stalled_5h(usage, hist):
    """#703: 5h reads 0% while its reset time moved forward on 2 passes in a row (3 readings, lanes busy) = nothing is being counted."""
    try:
        if float(usage["five_h_pct"]) != 0: return False
        rows = [h for h in (hist or [])[-2:]]
        if len(rows) < 2 or any(h.get("pct") != 0 or not h.get("busy") for h in rows): return False
        a, b, c = _ts(rows[0].get("reset")), _ts(rows[1].get("reset")), _ts(usage.get("five_h_reset"))
        return None not in (a, b, c) and a < b < c
    except (TypeError, ValueError): return False

def week_gate(gv, g, stalled=False):
    """Pure (#703): hard bounds on the week. W >= 99: no new run (express too); W >= C (99 - reserve): only express, and only while W < 98.
    limit_hit = W >= 99 or a stalled 5h counter; it stops everything and puts died runs back in the queue. `hard` = survives a 5h reset."""
    W, C = gv.get("week_pct"), gv.get("c", 99 - g.get("reserve", 5))
    if gv.get("week_reset") is not None and gv["week_reset"] <= (gv.get("now") or _R().time.time()): W = None     # reading is from before the weekly reset (#698)
    top = 99
    if end_free(g, gv.get("week_reset"), gv.get("now") or _R().time.time()): top, C, gv["end_free"] = 100, 100, True      # #2875: the last hours: spend it all
    gv["limit_hit"] = bool((W is not None and W >= top) or stalled)
    gv["hard"] = gv["limit_hit"] or (W is not None and W >= C)
    if gv["limit_hit"]:
        gv["stop"] = True
        gv["why"] = f"limit hit: week {W:.0f}% >= {top}%, no new run" if W is not None and W >= top else "limit hit: 5h 0% and its reset keeps moving forward, nothing is counted"
    elif W is not None and W >= C:
        gv["stop"] = True; gv["why"] = f"week {W:.0f}% >= {C:.0f}%: only express runs"
    return gv

def zero_note(gv, now=None):
    """Pure (#3289): why the allowed lanes are 0 and until when -> {"text", "until"} or None when lanes > 0. Only three 0s are allowed: the safety stop
    (until the stop moves), the week budget 0 (#3501: until its expected restart time, hours) and the pace brake (at most 1 h, until brake_until); anything else is named as the bug it is."""
    if not gv.get("stop") and (gv.get("lanes") or 0) > 0: return None
    if gv.get("stop"): return {"text": f"0 lanes because safety stop ({gv.get('why')}), until the stop moves", "until": None}
    if gv.get("pause_until"):
        return {"text": "0 lanes because the owner paused starts", "until": gv["pause_until"]}
    if gv.get("lane_hold_until") is not None:
        return {"text": gv["lane_rule"], "until": gv["lane_hold_until"]}
    if gv.get("owner_lanes") == 0:
        return {"text": "0 lanes because the owner ordered 0", "until": (gv.get("override") or {}).get("until")}
    if (gv.get("budget_zero") or {}).get("text"):      # #3501: the week budget would run out: why, and the expected restart time
        z = gv["budget_zero"]; return {"text": z["text"], "until": z.get("until")}
    if (gv.get("auto") or {}).get("binding") == "5h":
        return {"text": "0 lanes because the 5-hour window cannot pay a lane, until it resets", "until": gv.get("reset")}
    if gv.get("pace_brake"):
        u = float((gv.get("pace") or {}).get("brake_until") or 0)
        try: import israel_time; at = israel_time.fmt(u)[-5:] if u else "?"
        except Exception: at = "?"
        return {"text": f"0 lanes because pace brake (at most 1 h), until {at}", "until": u or None}
    return {"text": "0 lanes with NO REASON (no pace brake, no safety stop): a bug, the floor is 1", "until": None}

WAIT_S = 30 * 60      # #6592: ready work that has waited this long for a lane is explained

def _clock(t):
    """'12-30 17:00' Israel time."""
    import israel_time
    return israel_time.fmt(t)[5:]

def _one_more(gv, now):
    """pure (#6592): what must change for one more worker: the first thing that holds the count now."""
    a, rates = gv.get("auto") or {}, gv.get("rates")
    lanes = 0 if gv.get("stop") else int(gv.get("lanes") or 0)
    if gv.get("stop"): return "the safety stop must end"
    if gv.get("pause_until"): return f"the owner's pause must end ({_clock(gv['pause_until'])})"
    z = gv.get("budget_zero")
    if z and not z.get("enough", True): return f"the weekly reset must come ({_clock(z['until'])}, by itself)"      # week budget gone: no brake or hold end, as `why` says
    wanted = min(gv.get("owner_lanes",gv.get("formula_lanes", lanes)), gv.get("formula_lanes", lanes))      # what the count would be without the hold
    if gv.get("lane_hold_until") and wanted > lanes: return f"the 30-minute hold must end ({_clock(gv['lane_hold_until'])})"
    if gv.get("owner_lanes") is not None and gv["owner_lanes"] <= lanes < int(gv.get("formula_lanes", lanes)):
        return f"the owner's order of {gv['owner_lanes']} must allow more"
    if z: return f"the budget 0 must end (expected {_clock(min(z['until'], z.get('since', now) + budget_zero.BRAKE_S))}, by itself)"
    if a.get("binding") == "5h": return "the 5-hour window must reset" + (f" ({_clock(gv['reset'])})" if gv.get("reset") else "")
    if gv.get("budget_zero_capped") and a.get("lanes", 0) > lanes: return "the week forecast must pay a worker again (the budget 0 brake was used today)"
    if not a or not rates: return "a measured burn is needed (not measured now)"
    if lanes >= int(gv.get("n_hi") or lanes + 1): return f"the ceiling of {gv['n_hi']} must rise"
    rate = a["room"] / a["hours_left"]
    if not a.get("pace_free", True) and a.get("pace_rate") is not None: rate = min(rate, a["pace_rate"])
    other = rate - (lanes + 0.5) * a["cost"]          # auto_lanes.plan: lanes = round((rate - other) / cost)
    if other > 0: return f"everything else must fall to {other:.2f}%/h"
    import pace
    return f"today's share pays no further worker even with nothing else running; the next budget day starts {_clock(pace.day_bounds(gv['week_reset'], now)[1])}"

def wait_text(gv, waiting, now):
    """pure (#6592): ONE sentence: how many ready tasks wait, points and hours left, one worker's cost, everything else's use, and what must change for one more."""
    rates, W, reset = gv.get("rates"), gv.get("week_pct"), gv.get("week_reset")
    if W is None or reset is None: left = "points and hours left unknown (no week reading)"
    else:
        target = gv.get("plan_target", gv.get("target", 100.0))
        left = f"{max(0.0, target - W - float(gv.get('owner_kept') or 0.0)):.0f} points and {max(0.0, reset - now) / 3600:.0f} h left in the week"
    use = f"one worker costs {rates['cost']:.2f}%/h, everything else uses {rates['base_h']:.2f}%/h" if rates else "the cost of a worker and of everything else is not measured"
    return f"{waiting} ready tasks wait: {left}, {use}; for one more: {_one_more(gv, now)}"

def wait_step(gv, previous, ready, running, now):
    """#6592: remember since when ready work has no free lane (governor.json `wait_since`); after WAIT_S the decision carries `wait_text`.
    running = runner.lane_running's record: `working` (the one working count) or else `n`."""
    out = {k: v for k, v in gv.items() if k not in ("wait_since", "wait_text")}
    busy = running.get("working", running.get("n"))
    allowed = 0 if gv.get("stop") else int(gv.get("lanes") or 0)
    held = max(0, int(ready or 0) - max(0, allowed - int(busy or 0)))
    if ready is None and previous.get("wait_since"): return {**out, "wait_since": previous["wait_since"]}      # unknown this pass: the clock goes on
    if not held: return out
    since = previous.get("wait_since") or now
    out["wait_since"] = since
    try:
        if now - since >= WAIT_S: out["wait_text"] = wait_text(gv, held, now)
    except (TypeError, ValueError, KeyError): pass
    return out

def decision_line(gv, busy=0, now=None):
    """Pure (#1138): ONE plain line per governor decision: result | rule used | inputs. E.g.
    '2 lanes | rule: floor 2 (ready work) | week 9%, 161 h to reset, budget 0.53%/h, base burn 0.89%/h (fit), lane 0.20%/h (prior), 1 busy, 95 ready, 5h 11%'."""
    n = 0 if gv.get("stop") else gv.get("lanes")
    rule = f"stop ({gv['why']})" if gv.get("stop") else gv.get("lane_rule") or gv.get("rule") or gv.get("why") or "?"
    if not gv.get("stop") and gv.get("override") and "override" in str(gv.get("why")): rule = rule + " after override " + override_text(gv["override"])
    ins = []
    if gv.get("week_pct") is not None: ins.append(f"week {gv['week_pct']:.0f}%")
    if gv.get("hours") is not None: ins.append(f"{gv['hours']:.0f} h to reset")
    if gv.get("budget_h") is not None: ins.append(f"budget {max(0.0, gv['budget_h']):.2f}%/h")
    how = (gv.get("rates") or {}).get("source")          # #2875: 'measured' / 'carried' beats the fit and the priors
    if gv.get("b0") is not None: ins.append(f"base burn {gv['b0']:.2f}%/h" + (f" ({how})" if how else " (fit)" if gv.get("fit") else " (prior)"))
    if gv.get("b") is not None: ins.append(f"lane {gv['b']:.2f}%/h" + (f" ({how})" if how else " (fit)" if gv.get("fit") and gv.get("burn_b") else " (prior)"))
    ins.append(f"{busy} busy")
    if gv.get("ready") is not None: ins.append(f"{gv['ready']} ready")
    if gv.get("limits"): ins.append(limits.line(gv["limits"]) + "; " + limits.split_text(gv["limits"]["split"]))
    elif gv.get("pct") is not None: ins.append(f"5h {gv['pct']:.0f}%")
    if gv.get("credit_line"): ins.append(gv["credit_line"])     # #1465: the API credit review lane (reviewing / used up / key bad / bottleneck)
    zn = zero_note(gv, now) if n == 0 else None
    return f"{n} lanes | rule: {rule} | " + (f"{gv['wait_text']} | " if gv.get("wait_text") else "") + ", ".join(ins) + (f" | {zn['text']}" if zn else "")

def governor_text(gv):
    """'governor: 3 lanes: week 40%, behind pace (need 0.6%/h), 9 ready, reserve 5% · 5h 20% (cap 97%)' (#705); a stale / limit reading: 'governor: N lanes (why)'."""
    n = 0 if gv["stop"] else gv["lanes"]
    why = gv["why"]
    if gv.get("lane_rule"):
        why = f"{gv['lane_rule']} · {why}"
    if gv.get("wait_text"):      # #6592 first: the console card cuts the line at 300 characters
        why = f"{gv['wait_text']} · {why}"
    if gv.get("need") is None:
        both = ""
        if gv.get("limits"):
            both = " · " + limits.line(gv["limits"])
        return f"governor: {n} lanes ({why})" + both + (" · STOP" if gv["stop"] else "")
    s = f"governor: {n} lanes: {why}"
    if gv.get("b") is not None: s += f" · b̂ {gv['b']:.2f}%/h" + (f" ({gv['rates']['source']})" if gv.get("rates") else "" if gv.get("fit") else " (prior)")
    if gv.get("week_projected") is not None: s += f" · will reach about {gv['week_projected']:.0f}% at reset: week -> {gv['week_projected']:.0f}% ({gv.get('week_slope') or 'slope'}, b0 {gv['b0']:.2f}%/h)"
    if gv.get("limits"):
        s += " · " + limits.line(gv["limits"])      # #6455
    elif gv.get("pct") is not None: s += f" · 5h {gv['pct']:.0f}% (cap {gv.get('target', _R().GOV['cap_5h']):.0f}%)"
    if gv.get("auto"): a = gv["auto"]; s += f" · today {a['used']:.1f}% of soft limit {a['limit']:.1f}%"      # #2412
    if gv.get("override"): s += " · mode " + override_text(gv["override"])
    if gv.get("cap_note"): s += " · " + gv["cap_note"]          # #2358: the manual cap says when it ends
    if (gv.get("ci_gate") or {}).get("warning"): s += " · CI " + gv["ci_gate"]["reason"]      # #2606: a warning, never a cut
    if gv.get("p") is not None: s += f" · p {gv['p']:.2f} budget: " + ("behind, shift +1" if gv.get("shift") else "tight, fewer lanes")
    return s + (" · STOP" if gv["stop"] else "")

def core_text():
    """#903: ' · core limit 6 (rule: raised: ...)' / ' · core limit 5 (owner override)' for the governor line (panel + dashboard); '' on any error."""
    try: return " · " + core_limit.text(_R().CFG, _R().CORE_LIMIT_FILE)
    except Exception: return ""

def core_waiting(issues, gv, core_held_n=0):
    """#903: the ready core issues that select() leaves out ONLY because of the core limit (not blocked, Acceptance list present, not held
    by the pace rule): select with the limit vs select without it, both with unlimited lanes. #5830: a task marked auto-wait still waits: judged without the mark."""
    pool, _ = _R().gate(_R().auto_wait.view(issues))
    hold = None
    if gv.get("pace_far"):
        import pace
        hold = lambda labels: not (pace.urgent(labels) or fast_path.urgent(labels))
    off = {i["number"] for i in pool if "in-progress" in i["labels"] and _R().off_lane(i["number"])}
    big = 10 ** 6
    free_ = {i["number"] for i in _R().select(pool, big, big, _R().EXPRESS, core_held_n, None, off, hold, None, _R().CANARY_SLOT, _R().FAST_LANES)}
    lim = {i["number"] for i in _R().select(pool, big, _R().core_limit_now(), _R().EXPRESS, core_held_n, None, off, hold, None, _R().CANARY_SLOT, _R().FAST_LANES)}
    return sorted(n for n in free_ - lim if any(i["number"] == n and _R().lane_of(i["labels"]) == "core" for i in pool))

def core_limit_pass(issues, gv, now=None, core_held_n=0):
    """#903: one step of the core limit rule per runner pass (at most one change per hour inside it). Free lanes = the governor's lanes minus
    the busy ones; waiting = core issues held only by the limit (core_waiting), timed from when they started waiting (.runs/core_wait.json).
    A change is logged with its reason and sent as ONE silent owner notice. Never raises (an error is one log line)."""
    try:
        now = now or _R().time.time()
        if _R().CFG.get("max_core") is not None or _R().DRY: return
        _R().RUNS.mkdir(exist_ok=True)
        import lane_count; busy = len(lane_count.working(issues, _R().off_lane, _R().CANARY_SLOT > 0))      # #3062: the one lane definition
        wf = _R().RUNS / "core_wait.json"
        try: prev = json.loads(wf.read_text(encoding="utf-8")).get("since")
        except (OSError, ValueError, AttributeError): prev = None
        since = core_limit.wait_since(prev, core_waiting(issues, gv, core_held_n), now)
        if since != prev: wf.write_text(json.dumps({"since": since}), encoding="utf-8")
        sp = _R().RUNS / "stats.jsonl"
        events = []
        for l in (sp.read_text(encoding="utf-8").splitlines()[-5000:] if sp.exists() else []):
            try: events.append(json.loads(l))
            except ValueError: pass
        conflicts, merged = core_limit.counts(events, now, core=frozenset(i["number"] for i in issues if _R().lane_of(i["labels"]) == "core"))
        before = core_limit.current(_R().CFG, _R().CORE_LIMIT_FILE)
        st = core_limit.apply(_R().CFG, _R().CORE_LIMIT_FILE, now, max(0, (0 if gv.get("stop") else gv["lanes"]) - busy), None if since is None else now - since, conflicts, merged)
        if st.get("limit") != before:
            _R().log_line(f"{datetime.fromtimestamp(now).astimezone():%Y-%m-%d %H:%M:%S} core limit {before} -> {st['limit']} ({st.get('reason')})")
            send = _R().CORE_NOTICE
            if send is None:
                import owner_push
                send = lambda t: owner_push.send(t, silent=True)
            send(core_limit.notice(before, st["limit"], st.get("reason")))
    except Exception as e:
        _R().log_line(f"[runner] #903 core limit rule skipped: {type(e).__name__}: {e}")

def budget_text():
    """#1105: ' · GitHub 35% slow' (budget_watch.py) on the governor line (panel + dashboard + console); '' when unknown or on any error."""
    try:
        import budget, budget_watch as BW
        p = budget.pct(); return (" · " + BW.line(BW._load(_R().RUNS), p)) if p is not None else ""
    except Exception: return ""

def alarm_text():
    """#710: ' · ALARM: UNDERUSE · IDLE' (usage_alarms.py) appended to the governor line (panel + dashboard); '' when none or on any error."""
    try:
        import usage_alarms; return usage_alarms.line()
    except Exception: return ""

def governor_now(now=None, *, fallback_lanes=None):
    """#279: the last governor decision (.runs/governor.json, < 15 min old) without taking a new usage sample -> {lanes, stop, pct};
    missing or stale -> the supplied fallback, or the configured governor fallback. A stop from before the 5h reset is over (#269)."""
    now = _R().time.time() if now is None else now
    try:
        gv = json.loads((_R().RUNS / "governor.json").read_text(encoding="utf-8"))
        if "lane_changed_at" in gv or (now - gv["at"] < 15 * 60 and not pace_brake_over(gv, now) and not budget_zero.over(gv, now)):     # #1516 review: a passed brake end makes the 0 stale at once; #3501: so does a passed budget 0 end
            return {**({"budget_zero": True} if budget_zero.held(gv, now) else {}), "lanes": int(gv["lanes"]), "stop": bool(gv["stop"] and (gv.get("hard") or not (gv.get("reset") and gv["reset"] <= now))), "pct": gv.get("pct"),
                    "week_pct": gv.get("week_pct"), "limit_hit": bool(gv.get("limit_hit")), "shift": 1 if gv.get("shift") == 1 else 0,
                    "pace_far": bool(gv.get("pace_far")),
                    **{k: gv[k] for k in ("lane_changed_at", "lane_rule") if k in gv}}
    except Exception: pass      # #1491: a stale night 0 is NOT kept here (it would start no pass, so no new governor value until 07:00): watchdog.refresh_governor recomputes it
    if fallback_lanes is None:
        fallback_lanes = GOV_FIX_FLOOR() if _R().GOV["fix_inputs"] else _R().REMOTE_LANES
    return {"lanes": fallback_lanes, "stop": False, "pct": None, "week_pct": None, "limit_hit": False, "shift": 0, "pace_far": False}
