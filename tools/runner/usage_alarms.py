"""#710 usage alarms: the owner hears early when the week budget is wasted or about to run out, one fix per alarm.
Rules (pure, evaluate()): LANES-SHORT (#5529), UNDERUSE, STOPPED, IDLE, BEHIND, OVERUSE, STALE, PLAN CHANGED (info only). Inputs: the governor dict
(.runs/governor.json: week_pct, week_reset, need, n_hi, lanes, b, b0, mode, stale_since), the last busy-lane count and the
usage_hist samples. Sent by the watchdog's usage_tick (watchdog tell + owner push), each rule at most once per `every_h` hours;
active alarms are kept in .runs/usage_alarms.json and appended to the governor line (panel + dashboard). Never fixes anything.
#5683: at 95% of the week one NEEDS OWNER message goes to the inspector (time to reset), once per week window."""
import json, os, time
from pathlib import Path
import localcfg   # #1837

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
try: _C = localcfg.load(HERE)
except Exception: _C = {}
CFG = {"every_h": float(_C.get("usage_alarm_every_h", 3)), "underuse": float(_C.get("usage_underuse_pct", 94)),
       "idle_min": float(_C.get("usage_idle_min", 20)), "stopped_min": float(_C.get("usage_stopped_min", 15)),
       "behind_ratio": float(_C.get("usage_behind_ratio", 0.5)),
       "behind_h": float(_C.get("usage_behind_h", 3)), "short_min": float(_C.get("usage_lanes_short_min", 30)), "overuse": float(_C.get("usage_overuse_pct", 100))}
STATE = "usage_alarms.json"
RESET_ASK_PCT = 95      # #5683: the owner resets the week by hand; he is told before the weekly stop

def burn_3h(hist, now, w, reset, cfg):
    """Pure: week-% per hour burned over the last behind_h hours (same week only), None when the samples do not cover ~85% of it."""
    rows = [h for h in hist or [] if h.get("week") is not None and now - h.get("at", 0) <= cfg["behind_h"] * 3600 + 600]
    if not rows: return None
    first = min(rows, key=lambda h: h["at"])
    span = (now - first["at"]) / 3600
    if span < 0.85 * cfg["behind_h"] or w < first["week"]: return None    # too little data, or the week reset in between
    return (w - first["week"]) / span

def pace_alarm(hist, now, target_h, hours=3, hi=1.5, lo=0.5):
    """#2412 pure: the daily usage pace (week-% per hour, per hour of the last `hours`) against the soft daily limit / 24 h: above `hi` x it, or below `lo` x it, in ALL
    `hours` consecutive hours -> the alarm text, else ''. Unknown (no target, a window with fewer than 2 samples, the week reset in between) = ''. """
    try:
        if not target_h or target_h <= 0: return ""
        rows = sorted((h for h in hist or [] if isinstance(h.get("week"), (int, float)) and isinstance(h.get("at"), (int, float))), key=lambda h: h["at"])
        rates = []
        for k in range(hours):
            a, b = now - (k + 1) * 3600, now - k * 3600
            w = [h for h in rows if a - 60 <= h["at"] <= b + 60]
            if len(w) < 2 or w[-1]["week"] < w[0]["week"]: return ""
            rates.append((w[-1]["week"] - w[0]["week"]) / max(0.5, (w[-1]["at"] - w[0]["at"]) / 3600))
        if all(r > hi * target_h for r in rates): return f"The daily usage pace has been above {hi}x the soft limit for {hours} h in a row ({min(rates):.2f}%/h or more vs {target_h:.2f}%/h). Fix: none by hand, the governor lowers the lanes; check the governor line"
        if all(r < lo * target_h for r in rates): return f"The daily usage pace has been below {lo}x the soft limit for {hours} h in a row ({max(rates):.2f}%/h or less vs {target_h:.2f}%/h). Fix: check that work is ready and the lanes run (IDLE/STOPPED alarms)"
    except Exception: return ""
    return ""

def overuse_fine(gv, hist, W, now, cfg=CFG):
    """#4154 pure: True when the governor's own week forecast is below the overuse line AND the use of the last 24 h is within the soft daily limit (gv auto.limit, %/day).
    Then a short burst (the slope window) is a note, not a wake-up. An unknown forecast or limit = False (the alarm stays)."""
    wp, lim = gv.get("week_projected"), (gv.get("auto") or {}).get("limit")
    if not isinstance(wp, (int, float)) or not isinstance(lim, (int, float)) or lim <= 0 or wp >= cfg["overuse"]: return False
    rows = [h["week"] for h in hist or [] if isinstance(h.get("week"), (int, float)) and now - 86400 <= h.get("at", 0) <= now]
    return bool(rows) and W - min(rows) <= lim

def _cloud_estimated():
    """#2579: True when the last usage table counts cloud runs by the run-minute proxy (the split's coverage says cloud). Never raises."""
    try:
        import usage_split; return bool(((usage_split.load() or {}).get("coverage") or {}).get("cloud"))
    except Exception: return False

def reset_ask(gv, now, told, cfg=_C):
    """#5683 pure: -> (message for the inspector or "", told). `told` = this week window had its message; a meter below RESET_ASK_PCT (a reset) arms it again.
    An unknown meter or a window that already ended changes nothing."""
    W, reset = gv.get("week_pct"), gv.get("week_reset")
    if W is None or (reset is not None and reset <= now): return "", told
    if W < RESET_ASK_PCT: return "", False
    if told: return "", True
    return (f"NEEDS OWNER: time to reset. The week usage is at {W:.0f}%; new runs stop at {float(cfg.get('governor_week_stop', 97)):.0f}% "
            "until the weekly reset. Tell the owner to reset now."), True

def _to_inspector(text):
    import msg
    return msg.send("watchdog", "inspector", "ALARM", text)["rc"]

def evaluate(gv, busy, hist, now, st, cfg=CFG, live=None, split="", estimated=False):
    """Pure: -> ([(rule, text, info_only)], new idle/mode state). `st` = {idle_since, mode}. A rule's text names the number and one fix.
    live = (ready issues, busy lanes, lanes) read now from GitHub/lanes (#1067): IDLE uses ONLY this, never the governor file (a stuck pass leaves it stale); None = no IDLE."""
    out, st = [], dict(st or {})
    sp = f" {split}." if split else ""          # #1306: how much of the burn is the system's own and how much is outside it
    est = " Cloud runs are estimated by run-minutes (proxy), not measured." if estimated else ""      # #2579
    sp += est
    mode = gv.get("mode")
    if mode and st.get("mode") and mode != st["mode"] and "none" not in (mode, st["mode"]):
        out.append(("PLAN CHANGED", f"The usage buckets changed: {st['mode']} -> {mode}. Fix: none needed, the governor re-plans by itself (info only)", True))
    if mode: st["mode"] = mode
    bz = bool(gv.get("budget_zero"))       # #3501: the governor holds the workers on purpose (the week budget would run out): no under-use / stopped / idle / behind alarm
    if bz:
        live = None
        for k in ("stopped_since", "idle_since", "held_since", "short_since"): st.pop(k, None)      # the clocks start from zero when the budget 0 ends
    if live and live[0] > 0 and live[1] == 0:                    # #1137: nothing runs at all, whatever the lane count says (also 0 lanes)
        st.setdefault("stopped_since", now)
        if now - st["stopped_since"] >= cfg["stopped_min"] * 60:
            out.append(("STOPPED", f"Nothing is running for {(now - st['stopped_since']) / 60:.0f} min while {live[0]} issue(s) are ready ({live[2]} lanes). "
                                   "Fix: check the governor line and the pass; speed up with governor.py rule boost <N> --for 3h --reason ..", False))
    elif live is not None: st.pop("stopped_since", None)         # GitHub unreadable (None): the clock stays
    if live and live[0] > 0 and 0 < live[1] < live[2]:
        st.setdefault("idle_since", now)
        if now - st["idle_since"] > cfg["idle_min"] * 60:
            out.append(("IDLE", f"{live[1]} of {live[2]} lanes busy for {(now - st['idle_since']) / 60:.0f} min while {live[0]} issue(s) are ready. "
                                f"Cause: {_idle_cause(gv, live)}. {_owner_line()} Fix: remove that holder (the cause above).", False))
    else: st.pop("idle_since", None)
    held = dict(live[3]) if live and len(live) > 3 and live[3] else {}      # #2724: ready issues that cannot start, by holder ({owner, core} counts)
    held.pop("owner_prs", None)      # #6839: open PRs that wait for the owner's card are not ready issues
    fac = held.pop("factory", 0)      # #4260: the factory cap has its own alarm below (30 min), not IDLE-HELD
    if live and live[0] == 0 and fac > 0 and live[1] < live[2]:
        st.setdefault("factory_since", now)
        if now - st["factory_since"] > 30 * 60:
            out.append(("FACTORY-CAP", f"The factory start cap alone holds all ready work for {(now - st['factory_since']) / 60:.0f} min: {fac} ready issue(s) wait while {live[1]} of {live[2]} lanes are busy. "
                                       "Fix: label a game issue ready (a game start frees them), check that game issues carry the game label, or raise factory_max_pct", False))
    else: st.pop("factory_since", None)
    if live and live[0] == 0 and sum(held.values()) > 0 and live[1] < live[2]:
        st.setdefault("held_since", now)
        if now - st["held_since"] > cfg["idle_min"] * 60:
            import ready_hold
            out.append(("IDLE-HELD", f"{live[1]} of {live[2]} lanes busy for {(now - st['held_since']) / 60:.0f} min: {sum(held.values())} ready issue(s) cannot start, "
                                     f"main holder: {ready_hold.main_cause(held)} (not the governor). Fix: none by the governor; answer the owner card / wait for the core limit", True))
    elif live is not None: st.pop("held_since", None)       # GitHub unreadable (None): the clock stays
    a = gv.get("auto") or {}
    need_l, allowed = a.get("need_lanes"), gv.get("lanes")      # #5529: the governor itself allows fewer lanes than the target needs
    day = a.get("lanes") if a.get("far_below") else None      # #5486: usage far below today's share: the count must reach the plan, or a later step / cap holds it
    if day is not None and allowed is not None and day > allowed: need_l = max(need_l or 0, day)
    if live is not None:                                                               # GitHub unreadable (None): the clock stays
        if live[0] > 0 and not bz and not gv.get("stop") and need_l is not None and allowed is not None and need_l > allowed:
            st.setdefault("short_since", now)
            if now - st["short_since"] >= cfg["short_min"] * 60:
                out.append(("LANES-SHORT", f"{need_l} lanes are needed to reach the week target and today's share but {allowed} are allowed, for {(now - st['short_since']) / 60:.0f} min "
                                           f"with {live[0]} issue(s) ready. Fix: read the governor line for the step that holds the count; speed up with governor.py rule boost <N> --for 3h --reason ..", False))
        else: st.pop("short_since", None)
    if gv.get("stale_since") is not None:
        out.append(("STALE", f"The usage reading is stale since {time.strftime('%H:%M', time.localtime(gv['stale_since']))}; lanes hold, then drop to the floor. "
                             + (f"Cause: {gv['stale_why']}." if gv.get("stale_why") else "Fix: check that the panel is open and writing .runs/usage.json"), False))      # #4171: names the source that stopped and what restarts it
    W, reset = gv.get("week_pct"), gv.get("week_reset")
    if W is None or reset is None or gv.get("need") is None or reset <= now: return out, st
    H, b, b0 = (reset - now) / 3600, gv.get("b") or 0.2, gv.get("b0") or 0.0
    n_hi, need, lanes = gv.get("n_hi") or 0, gv["need"], gv.get("lanes") or 0
    full = W + (b * n_hi + b0) * H
    sl, sname = __import__("pace").slope_projection(hist, W, reset, now)      # #1654: ONE slope of at least 24 h (or week-to-date), never the 6 h fit
    wp = gv.get("week_projected")                          # the governor's own number: the SAME function over the same samples (#1384: one number in the alarm and the line)
    if gv.get("rates") and wp is not None: proj, used = wp, f"measured burn of the last day, base burn {b0:.2f}%/h"      # #2875: the one forecast the lanes use
    elif sl is not None: proj, used = sl, f"{sname}, base burn {b0:.2f}%/h"
    elif wp is not None and gv.get("week_slope"): proj, used = wp, f"{gv['week_slope']}, base burn {b0:.2f}%/h"
    else: proj = None      # #1384: too few samples for a slope (a young week, a gap, an older file with a 6 h number): the prior burn raises NO alarm (the governor line says 'no slope yet')
    if full < cfg["underuse"] and not bz and not (proj is not None and proj >= cfg["overuse"]):      # #2979: never UNDERUSE and OVERUSE in one tick (opposite advice)
        if n_hi > 0:
            out.append(("UNDERUSE", f"Even at full speed the week ends at {full:.0f}% (< {cfg['underuse']:.0f}%): {cfg['underuse'] - full:.0f}% of the budget will be left over. "
                                    f"Fix: add ready issues (N_hi is {n_hi:.0f} now){sp}", False))
        else:      # no ready issue: 'full speed' would only be the base burn, so say the queue is empty instead
            out.append(("UNDERUSE", f"The ready queue is empty: with nothing to run the week ends at {full:.0f}% (< {cfg['underuse']:.0f}%): {cfg['underuse'] - full:.0f}% of the budget will be left over. "
                                    f"Fix: add ready issues{sp}", False))
    if proj is not None and proj >= cfg["overuse"]:
        fine = overuse_fine(gv, hist, W, now, cfg)      # #4154: a burst with a fine week forecast and today under its allowance is a note (info only), not a wake-up
        out.append(("OVERUSE", (f"Note only (a short burst): the short slope reaches {proj:.0f}% but the week forecast is {gv['week_projected']:.0f}% and today is under its allowance (now {W:.0f}%, {busy} busy lanes). No action." + sp) if fine else
                               f"The week is projected to reach {proj:.0f}% before the reset (now {W:.0f}%, {busy} busy lanes, {used}). " +
                               ("Fix: lanes are already at the floor; lanes cannot be lowered further, so lower the base burn (long control sessions, owner chats); never a weaker model or effort"
                                if lanes <= (gv.get("n_lo") or 0) else "Fix: lower governor_ceiling or park low-priority issues") + sp, fine))   # #1220
    if proj is not None and (reset - now) <= 2 * 86400 and not (97 <= proj <= 101):      # #2412/#2875: the projection should land near 100 % in the last two days
        out.append(("PROJECTION", f"The week will reach about {proj:.0f}% at the reset ({'under 97%: budget left over' if proj < 97 else 'over 101%: the week stop will bite early'}; now {W:.0f}%, {used}). "
                                  "Fix: none by hand, the soft daily limit sets the lanes; check the governor line if it stays out of 97-101", False))
    on_target = bool(gv.get("rates")) and wp is not None and wp >= cfg["underuse"]      # #3042: a measured forecast on target: no "add work" alarms (BEHIND, slow PACE)
    pc = pace_alarm(hist, now, ((gv.get("auto") or {}).get("limit") or 0) / 24.0)
    if pc and not (on_target and "below" in pc) and not (bz and "below" in pc): out.append(("PACE", pc, False))
    bn = burn_3h(hist, now, W, reset, cfg)
    if need > 0 and not on_target and not bz and bn is not None and bn < cfg["behind_ratio"] * need:
        out.append(("BEHIND", f"Burn over {cfg['behind_h']:.0f} h is {bn:.2f}%/h, below {cfg['behind_ratio'] * 100:.0f}% of the {need:.2f}%/h needed. "
                              "Fix: add ready issues or more parallel lanes" + sp, False))
    return out, st

READER_WAIT_S = 15 * 60      # the same limit as the governor's "the reader stopped": how long the reader gets after a wake, and from when usage_repair owns a silent one

def after_sleep(found, woke, now, cfg=CFG):
    """#5548 pure: `found` without the alarms that only measure a PC sleep: STALE while the reader has had no time since the wake; BEHIND / PACE while their window still holds sleep."""
    drop = set()
    if now - woke < READER_WAIT_S: drop.add("STALE")
    if now - woke < cfg["behind_h"] * 3600: drop |= {"BEHIND", "PACE"}
    return [f for f in found if f[0] not in drop]

def reader_stopped(runs, now):
    """#5548: True when usage.json exists but the reader stopped writing it: usage_repair then asks again and raises the ONE alarm (USAGE-READ-STUCK), so STALE sends none."""
    import usage_repair
    try: ra = usage_repair.read_at_of(json.loads((Path(runs) / "usage.json").read_text(encoding="utf-8")))
    except (OSError, ValueError): return False
    return ra is not None and now - ra > READER_WAIT_S

def due(found, sent, now, every_h=None):
    """Pure: found [(rule, text, info)] + {rule: last sent} -> ([texts to send now], new sent). At most once per rule per every_h."""
    every_h = CFG["every_h"] if every_h is None else every_h
    texts, sent = [], dict(sent)
    for rule, text, info in found:
        if now - sent.get(rule, 0) < every_h * 3600: continue
        sent[rule] = now; texts.append(f"{rule}: {text}")
    return texts, sent

def active(sent, found, now, every_h=None):
    """Pure: the rules firing now AND sent within every_h -> names for the panel line."""
    every_h = CFG["every_h"] if every_h is None else every_h
    return [r for r, _, info in found if not info and now - sent.get(r, 0) < every_h * 3600]

def resolve_ended(prev, firing, now, runs=None):
    """#3401: a rule that fired at the last tick and does not fire now has ENDED: its journal incident (key `USAGE-<RULE>|`, opened by the watchdog alarm hook) is closed as
    `condition_ended`, so the health panel's agent-alarm line shows what is true now and not only what was quiet for 24 h. A rule with no open incident changes nothing. Never raises."""
    try:
        import journal_events as E
        for r in sorted(set(prev or []) - set(firing or [])): E.incident_resolve(runs or RUNS, "USAGE-" + str(r).replace(" ", "-") + "|", "condition_ended", now)
    except Exception: pass

def line():
    """'ALARM: UNDERUSE · IDLE' for the governor line (panel + dashboard), '' when none."""
    try: d = json.loads((RUNS / STATE).read_text(encoding="utf-8"))
    except Exception: return ""
    return " · ALARM: " + " · ".join(d["active"]) if d.get("active") else ""

def _idle_cause(gv, live):
    """#3118: the real holder of startable work while lanes are free (ready_hold.idle_cause); never raises."""
    import ready_hold
    try: ref = __import__("runner").refusal_code()
    except Exception: ref = ""
    return ready_hold.idle_cause(gv.get("lanes"), live[1], live[2], ref)

def _owner_line():
    import ready_hold
    return ready_hold.owner_line_cached()

def tick(tell=print, log=print, now=None, send=None, busy=None, hist=None, alarm=None, live=None, frozen=None, frozen_s=None, wake=None, inspector=None):
    """#3311: governor kinds (gov_route.KINDS) go to the governor (wake + `active` in usage_alarms.json, which its usage_alarm hook reads), never to the owner or inspector; an alarm only if still true after 1 h.
    Watchdog hook: read governor.json + usage_hist.jsonl, send the due alarms, write usage_alarms.json.
    #1288: frozen time never counts. The STOPPED / IDLE clocks move forward by the frozen seconds since the last tick (the watchdog skips
    this tick while frozen), and while frozen nothing is sent, so right after unfreeze 'nothing is running' starts from zero."""
    now = now or time.time()
    import freeze
    if frozen is None: frozen = freeze.is_frozen(RUNS)
    if frozen_s is None: frozen_s = lambda a, b: freeze.frozen_seconds(RUNS, a, b)
    try: gv = json.loads((RUNS / "governor.json").read_text(encoding="utf-8"))
    except Exception: gv = {}                      # #1067: IDLE needs no governor file
    if hist is None:
        try: hist = [json.loads(l) for l in (RUNS / "usage_hist.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        except Exception: hist = []
    if busy is None: busy = int((hist[-1].get("busy") or 0)) if hist else 0
    try: d = json.loads((RUNS / STATE).read_text(encoding="utf-8"))
    except Exception: d = {}
    try: import usage_split; split = usage_split.sentence(usage_split.load(RUNS))
    except Exception: split = ""
    state, last = dict(d.get("state") or {}), d.get("at")
    gap = frozen_s(last, now) if last and now > last else 0
    for k in ("stopped_since", "idle_since", "held_since", "short_since"):
        if gap and state.get(k): state[k] += gap
    import pc_down
    woke = pc_down.last_end(pc_down.load(RUNS))      # #5548: no clock starts before the end of a PC sleep
    for k in ("stopped_since", "idle_since", "factory_since", "held_since", "short_since"):
        if state.get(k): state[k] = max(state[k], woke)
    if frozen:                                     # #1288: no alarm while frozen: only the clocks are kept
        try: (RUNS / STATE).write_text(json.dumps({**d, "state": state, "at": now}), encoding="utf-8")
        except OSError as e: log(f"usage alarms not saved: {e!r}")
        return []
    found, st = evaluate(gv, busy, hist, now, state, CFG, live=live, split=split, estimated=_cloud_estimated())
    found = after_sleep(found, woke, now)
    repair = reader_stopped(RUNS, now)
    texts, sent = due([f for f in found if not (repair and f[0] == "STALE")], d.get("sent", {}), now)
    firing = sorted({r for r, _, info in found if not info})
    resolve_ended(d.get("firing"), firing, now)         # #3401
    ask, told = reset_ask(gv, now, st.get("reset_told", False))      # #5683
    if ask:
        try: rc = (inspector or _to_inspector)(ask)
        except Exception as e: rc = 1; log(f"usage reset ask failed: {e!r}")
        told = rc == 0      # not delivered: the next tick asks again
    st["reset_told"] = told
    try:
        RUNS.mkdir(exist_ok=True)
        (RUNS / STATE).write_text(json.dumps({"state": st, "sent": sent, "active": active(sent, found, now) + [r for r, _, _ in found if repair and r == "STALE"], "firing": firing, "at": now}), encoding="utf-8")
    except OSError as e: log(f"usage alarms not saved: {e!r}")
    import gov_route
    try: gov_route.route(found, gov_route.load(RUNS), now, wake or (lambda k, t: log(f"usage warning {k} -> governor")),
                         (lambda r, s, t: alarm(r, s, "ALARM (usage): " + t)) if alarm else (lambda r, s, t: tell("ALARM (usage): " + t)), runs=RUNS)
    except Exception as e: log(f"gov_route failed: {e!r}")
    texts_all = texts; texts = [x for x in texts if not gov_route.is_governor_kind(x.split(":")[0])]
    notes = {r for r, _, info in found if info}       # #2726: the alarm path gets the same info-only mark evaluate() gave
    for x in texts:
        if alarm: alarm("USAGE-" + x.split(":")[0].replace(" ", "-"), "", "ALARM (usage): " + x, info=x.split(":")[0] in notes); continue   # #844: one alarm function
        tell("ALARM (usage): " + x)
        try: (send or __import__("owner_push").send)("ALARM (usage): " + x)
        except Exception: pass
    return texts_all
