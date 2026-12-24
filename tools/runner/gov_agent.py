"""#2875 the governor agent: a SHORT-LIVED Opus (medium or higher) step that reads ONE page prepared here, picks from options the script already
forecast, and answers with a few actions. In `run` it has NO tools (`talk` is an interactive session with the owner: its prompt, the permission mode and a deny list of edits, #2966): this script checks every action against its bounds and applies it (gov_rules.py), so the
agent cannot edit settings or permissions, use a paid API, change a model or an effort, park an issue or stop running work: there is no action for it.
Woken by HOOKS (a named event each; adding one = one function and one line in HOOKS) from the watchdog's gov_agent_tick, at most once per
`min_gap_min` and `max_per_day` times a day. Each decision is recorded with the result it expects (.runs/gov_decisions.jsonl) and checked by the
script next time; every applied action is reported to the orchestrator and shown by `governor.py status`.
The owner can talk to it: `gov_agent.py talk --quote "<owner words>"` opens a Herdr tab `governor` with the same page.
Commands: brief | run [--trigger <text>] | talk --quote Q | decisions. Config: [governor_agent] in config.toml (enabled = false = off).
Pure functions take their inputs; file IO and the model call only in snapshot()/run()/tick()/talk()."""
import atomic_io as AW
import model_pins
import json, os, re, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
STATE, DECISIONS, BRIEF = "gov_agent.json", "gov_decisions.jsonl", "gov_brief.txt"
DEFAULTS = {"enabled": True, "model": "opus", "effort": "medium", "every_h": 6.0, "min_gap_min": 60.0, "max_per_day": 8, "week_ending_h": 36.0,
            "forecast_change_pct": 10.0, "credit_share_min": 0.3, "silent_h": 24.0, "off_alarm_h": 24.0, "off_alarm_end_h": 3.0, "end_window_h": 72.0, "timeout_s": 600, "max_actions": 4}
STRONG = ("opus", "fable")                      # quality first: never a weaker model than Opus, never less than medium
EFFORTS = ("medium", "high", "xhigh", "max")
METRICS = ("week_pct", "week_projected", "credit_share", "lanes")
KEEP = 500

def settings(cfg):
    s = dict(DEFAULTS); s.update((cfg or {}).get("governor_agent") or {})
    if not any(m in str(s["model"]).lower() for m in STRONG): s["model"] = DEFAULTS["model"]
    if s["effort"] not in EFFORTS: s["effort"] = DEFAULTS["effort"]
    return s

def _num(x): return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None

def _json(path):
    try: d = json.loads(Path(path).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def _jsonl(path, since=0):
    out = []
    try: lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()[-20000:]
    except OSError: return out
    for l in lines:
        try: d = json.loads(l)
        except ValueError: continue
        if isinstance(d, dict) and (_num(d.get("ts", d.get("at"))) or 0) >= since: out.append(d)
    return out

def _write(path, text):
    p = Path(path); p.parent.mkdir(parents=True, exist_ok=True)
    AW.write_text(p, text)

def _il(t):
    import israel_time; return israel_time.fmt(t)

# ---------- what is going on ----------
CAP_WHY = "daily credit cap reached"

def _day(ts):
    from datetime import datetime
    return datetime.fromtimestamp(ts).date()

def credit_state(events, skips, balance, min_run, now, share_min, span=6 * 3600, ledger=None):
    """pure: the reviews of the last `span` s -> {reviews, credit, share, skip, cap_reached, stalled}. Stalled = credit is left for a run and the lane took less
    than share_min of at least 5 reviews, unless the most common reason is the daily cap and money really was spent on the day of that skip (#3024: that is the
    design, the reviews then run on the plan). `ledger` = [(ts, cost_usd)] of the credit lane; judged per skip day, so skips of yesterday still count after the
    day rolled over. A cap skip on a day with nothing spent (a cap too small for one run) is no excuse."""
    revs = [e for e in events if e.get("event") in ("review_pass", "review_fix") and e.get("ts", 0) > now - span and e.get("via") != "script"]
    on = sum(e.get("via") == "credit" for e in revs)
    spent = {}
    for ts, cost in ledger or []: spent[_day(ts)] = spent.get(_day(ts), 0.0) + (cost or 0.0)
    why = {}
    for s in skips:
        if s.get("ts", 0) > now - span:
            k = re.sub(r"\d+(\.\d+)?", "N", str(s.get("why")))       # the same reason with other numbers is one reason
            used = k.startswith(CAP_WHY) and spent.get(_day(s["ts"]), 0.0) > 0
            why[(k, used)] = why.get((k, used), 0) + 1
    top = max(why, key=why.get) if why else ("", False)
    share = on / len(revs) if revs else None
    left = balance is not None and balance >= min_run
    low = bool(left and len(revs) >= 5 and share < share_min)       # credit is left but the lane took few reviews
    return {"reviews": len(revs), "credit": on, "share": share, "balance_left": bool(left), "skip": top[0], "cap_reached": low and top[1], "stalled": low and not top[1]}

def snapshot(runs=None, cfg=None, now=None):
    """Everything the hooks and the page need, from local files only (no GitHub call)."""
    runs = Path(runs or RUNS); now = now or time.time(); cfg = cfg or {}
    import forecast, gov_rules, israel_time
    gv = _json(runs / "governor.json")
    hist = _jsonl(runs / "usage_hist.jsonl", now - 8 * 86400)
    st = gov_rules.load(runs)
    rates = forecast.scaled(forecast.rates(hist, now, runs, save=False), gov_rules.param("base_scale", 1.0, now, st=st), gov_rules.param("cost_scale", 1.0, now, st=st))
    reserve = gov_rules.param("reserve", float(cfg.get("auto_week_reserve", 3)), now, st=st)
    target = max(0.0, float(cfg.get("auto_week_goal", 99)) - reserve)
    week, reset = _num(gv.get("week_pct")), _num(gv.get("week_reset"))
    import owner_days
    margin = owner_days.plan(cfg, runs, now, hist, rates, reset, gov_rules.param("margin_scale", 1.0, now, st=st), int(cfg.get("governor_ceiling", 24)))
    kept = margin(now, reset) if reset and reset > now else 0.0
    days = owner_days.load(runs)
    busy_days = owner_days.line(days, cfg)
    live = owner_days.live(days, cfg, now)
    today = israel_time.now_il(now).date()
    owner = {"history": owner_days.history_line(days), "today": today.isoformat(), "busy_today": margin(now, now + 3600) > 0, "idle": owner_days.idle(hist, rates, now),
             "more": bool(live and live[1] > owner_days.extras(days, cfg).get(today.weekday(), 0.0))}
    try:
        import credit_pace
        ci = credit_pace.compute(cfg, runs, now)
        balance = ci["balance"] if ci["status"] not in ("unknown", "expired") else None
        min_run = float(credit_pace.settings(cfg)["max_budget_usd"]); enabled = bool((cfg.get("credit_review") or {}).get("enabled"))
    except Exception: balance, min_run, enabled = None, 3.0, False
    try:
        import credit_cap; ledger = credit_cap._rows(runs)
    except Exception: ledger = []
    credit = credit_state(_jsonl(runs / "stats.jsonl", now - 86400), _jsonl(runs / "credit_skips.jsonl", now - 86400), balance if enabled else None,
                          min_run, now, float(settings(cfg)["credit_share_min"]), ledger=ledger)
    return {"now": now, "gv": gv, "hist": hist, "rates": rates, "view": forecast.view(week, reset, now, rates, target, kept), "busy_days": busy_days, "owner": owner, "rule_max_h": float(cfg.get("governor_cap_max_h", 24)), "week": week, "reset": reset,
            "target": target, "alarms": sorted(_json(runs / "usage_alarms.json").get("active") or []), "rules": st, "credit": credit,
            "rows": _json(runs / "usage_by_entity.json").get("rows") or []}

# ---------- hooks: name -> (snapshot, memory, settings) -> (occurrence key, reason) or None. Add one: a function and a line in HOOKS. ----------
def h_schedule(s, mem, c):
    last = mem.get("last_run") or 0
    if s["now"] - last >= float(c["every_h"]) * 3600: return str(int(last)), f"regular check (every {float(c['every_h']):g} h)"

def h_week_started(s, mem, c):
    if s["reset"] and mem.get("reset") and s["reset"] - mem["reset"] > 86400: return str(int(s["reset"])), "a new week started: fresh budget, plan the ramp up"

def h_week_ending(s, mem, c):
    if s["reset"] and 0 < s["reset"] - s["now"] <= float(c["week_ending_h"]) * 3600:
        return str(int(s["reset"])), f"the week ends in {(s['reset'] - s['now']) / 3600:.0f} h: use what is left, no stall and no burst"

ALARM_QUIET_S = 24 * 3600                       # #5700: PACE, IDLE and STOPPED go off and on: an alarm is new only when it was not active this long
PACE_ALARMS = ("PACE", "PROJECTION")            # #5700: while an owner rule overrides the pace, the agent cannot act on these

def overridden(s):
    """pure: the alarms an owner rule already overrides (an owner rule in force, or the owner's lane override the governor obeys)."""
    import gov_rules
    owner = any(r.get("by") == gov_rules.OWNER for r in gov_rules.active(s["rules"], s["now"]))
    return PACE_ALARMS if owner or ((s.get("gv") or {}).get("override") or {}).get("mode") in ("lanes", "save") else ()

def new_alarms(s, mem):
    """pure: the alarms worth a look: not overridden and not active in the last 24 h (mem alarm_last = {alarm: when last seen active})."""
    last, skip = mem.get("alarm_last") or {}, overridden(s)
    return [a for a in s["alarms"] if a not in skip and s["now"] - last.get(a, 0) >= ALARM_QUIET_S]

def h_usage_alarm(s, mem, c):
    new = new_alarms(s, mem)
    if new: return f"{','.join(new)}@{int(s['now'])}", "new usage alarm: " + ", ".join(new)      # the time: the same alarm after a quiet day is a new occurrence

def h_forecast_change(s, mem, c):
    v, was = s.get("view"), _num(mem.get("forecast"))
    if v and was is not None and abs(v["recent"] - was) >= float(c["forecast_change_pct"]):
        return f"{v['recent']:.0f}", f"the week forecast moved from {was:.0f}% to {v['recent']:.0f}%"

def h_credit_stalled(s, mem, c):
    k = s["credit"]
    if k["stalled"]: return str(int(s["now"] // (12 * 3600))), f"credit lane stalled: {k['credit']} of {k['reviews']} reviews in 6 h on the credit while credit is left" + (f" ({k['skip']})" if k["skip"] else "")

def h_behind_goal(s, mem, c):
    v = s.get("view")
    if v and s["reset"] and 0 < s["reset"] - s["now"] <= 48 * 3600 and v["recent"] < s["target"] - 2:
        return (f"{int((s['reset'] - s['now']) // (6 * 3600))}:{int(s['reset'])}",
                f"the week is on course to end at {v['recent']:.0f}% and the goal is {s['target']:.0f}%: speed up")

def h_owner_day(s, mem, c):
    o = s.get("owner") or {}
    if o.get("busy_today") or o.get("more"):
        return o["today"] + (":more" if o.get("more") else ""), ("the owner uses more today than the history expected: adjust the margin" if o.get("more")
                                                                else "today is one of the owner's busy days: check the history and the margin")

def h_budget_zero(s, mem, c):
    """#3543: a budget 0 started, or the worker has been off more than 3 hours (once per 3 h block). The run caps are unchanged (may_run)."""
    if not (s["gv"] or {}).get("budget_zero"): return None
    since = mem.get("zero_since")
    if not since: return f"start:{int(s['now'])}", "a budget 0 started: the worker is off; check the start and stop dials"
    if s["now"] - since > 3 * 3600: return f"off:{int((s['now'] - since) // (3 * 3600))}:{int(since)}", "the worker has been off for more than 3 hours: check the start and stop dials"

HOOKS = (("schedule", h_schedule), ("behind_goal", h_behind_goal), ("owner_day", h_owner_day), ("week_started", h_week_started), ("week_ending", h_week_ending), ("usage_alarm", h_usage_alarm),
         ("forecast_change", h_forecast_change), ("credit_stalled", h_credit_stalled), ("budget_zero", h_budget_zero))

def fired(s, mem, c):
    """pure: the hooks with a NEW occurrence -> [(name, key, reason)]. A broken hook never stops the others."""
    out = []
    for name, fn in HOOKS:
        try: hit = fn(s, mem, c)
        except Exception: continue
        if hit and (mem.get("seen") or {}).get(name) != hit[0]: out.append((name, hit[0], hit[1]))
    return out

def off_since(mem, s):
    """#3994 pure: since when no worker may run although week budget remains (budget 0 or 0 lanes, not the owner's own cap, week under the target) -> epoch or None."""
    gv = s.get("gv") or {}
    off = (gv.get("budget_zero") or int(gv.get("lanes") or 0) == 0) and not gv.get("override") and not gv.get("stop")
    week = _num(s.get("week"))
    if not off or week is None or week >= float(s.get("target") or 0): return None
    return mem.get("off_since") or s["now"]

def off_alarm(mem, now, c, reset=None):
    """#3994 pure: the alarm text (once per off_alarm_h) when the workers have been off longer than off_alarm_h, else ''. It goes to the orchestrator, who tunes the dials.
    #5529: in the last end_window_h before the weekly `reset` a day is too long: off_alarm_end_h is enough (still at most one per off_alarm_h)."""
    since, every = mem.get("off_since"), float(c["off_alarm_h"])
    late = bool(reset) and 0 < reset - now <= float(c["end_window_h"]) * 3600
    h = float(c["off_alarm_end_h"]) if late else every
    if not since or now - since <= h * 3600 or now - (mem.get("off_alarmed") or 0) < every * 3600: return ""
    return (f"Workers have been off for more than {'a day' if h >= 24 else f'{h:g} h'}{' and the week is ending' if late else ''} ({(now - since) / 3600:.0f} h) while week budget remains. Fix (orchestrator, now, no owner): read python3 tools/runner/governor.py status, "
            "then lower the pacing dials inside their written ranges, e.g. python3 tools/runner/governor.py param set off_share <0.03-0.50> --for <h up to 48> --reason \"..\" first, then "
            "param set on_share <0.05-0.70> (the stop always stays below the start). Never the week stop, the owner's share, the end-of-week target or paid spend (no dial exists). See ORCHESTRATOR.md 'Budget pacing'.")

def may_run(mem, now, c):
    """pure: the brakes on the agent's own cost: '' or why not now."""
    if now - max(mem.get("last_run") or 0, mem.get("last_start") or 0) < float(c["min_gap_min"]) * 60: return "too soon after the last run"      # last_start: a run that crashed still counts
    if len([t for t in mem.get("runs") or [] if now - t < 86400]) >= int(c["max_per_day"]): return "the daily number of runs is used"
    if mem.get("running_since") and now - mem["running_since"] < float(c["timeout_s"]) + 60: return "a run is going on"
    return ""

def remember(mem, s, hits, now):
    """pure: what the next hooks compare with."""
    seen = dict(mem.get("seen") or {}); seen.update({n: k for n, k, _ in hits})
    last = {a: t for a, t in (mem.get("alarm_last") or {}).items() if now - t < ALARM_QUIET_S}
    last.update({a: now for a in [*s["alarms"], *(mem.get("woke_for") or [])] if a not in overridden(s)})      # woke_for: off again before the run read the page, still handled
    return {**mem, "seen": seen, "alarm_last": last, "woke_for": [], "reset": s["reset"] or mem.get("reset"), "last_run": now, "running_since": None,
            "forecast": s["view"]["recent"] if s.get("view") else mem.get("forecast"),
            "zero_since": (mem.get("zero_since") or now) if (s["gv"] or {}).get("budget_zero") else None, "runs": [t for t in mem.get("runs") or [] if now - t < 86400] + [now]}

# ---------- the one page ----------
def options(s):
    """pure: the forecast of each choice of lanes, from the same measured rates as every other view -> [(lanes, week % at the reset)]."""
    v = s.get("view")
    if not v: return []
    import forecast
    cur = int(s["gv"].get("lanes") or 0)
    return [(n, forecast.project(v["week_pct"], v["hours_left"], v["base_h"], v["cost"], n) + v.get("kept", 0.0)) for n in sorted({0, 1, 2, 4, 6, 8, 12, cur})]

DIAL_SETS = ((0.35, 0.20), (0.45, 0.30), (0.70, 0.50))      # #3543: eager, default, careful (start share, stop share)

def blocks(s):
    """pure: the planned first work block under three dial settings, from the script's own formulas -> lines. Nothing here is a guess of the agent."""
    v = s.get("view")
    if not v or not s.get("reset") or not s.get("rates"): return []
    import budget_zero
    gv = {"rates": s["rates"], "week_pct": s["week"], "week_reset": s["reset"], "owner_kept": v.get("kept", 0.0)}
    out = ["WORK BLOCKS (one worker, the first block under three dial settings; target %.0f%%):" % s["target"]]
    for on, off in DIAL_SETS:
        try:
            share, spare, h = budget_zero.share_of(gv, s["now"], s["target"])
            if spare <= 0: out.append(f"  start share {on:.2f} / stop share {off:.2f}: no spare, no block until the reset"); continue
            until, _ = budget_zero.restart(gv, s["now"], s["target"], 1, on)
            at = max(s["now"], until) if share < on else s["now"]
            g2 = {**gv}; run = budget_zero.stop_in(g2, at, s["target"], 1, off)
            out.append(f"  start share {on:.2f} / stop share {off:.2f}: starts {_il(at)}" + (f", runs about {run:.1f} h before no new starts" if run is not None else ""))
        except Exception: out.append(f"  start share {on:.2f} / stop share {off:.2f}: not computable")
    return out

def check(rows, s, now):
    """pure: the due expectations of earlier decisions -> (rows with `outcome` filled, those just checked)."""
    done = []
    for d in rows:
        e = d.get("expect") or {}
        if d.get("outcome") or e.get("metric") not in METRICS or _num(e.get("value")) is None or now < (d.get("check_at") or 1e18): continue
        m, actual = e["metric"], None
        if d.get("reset") and s["reset"] and s["reset"] - d["reset"] > 86400: d["outcome"] = "void (the week reset in between)"; done.append(d); continue
        if m == "week_pct":
            past = [h for h in s["hist"] if _num(h.get("week")) is not None and h.get("at", 0) <= d["check_at"]]
            actual = _num(past[-1]["week"]) if past else None
        elif m == "week_projected" and s.get("view"): actual = s["view"]["recent"]
        elif m == "credit_share": actual = s["credit"]["share"]
        elif m == "lanes": actual = _num(s["gv"].get("lanes"))
        if actual is None: d["outcome"] = "unknown"
        else:
            ok = actual <= float(e["value"]) if e.get("op") == "<=" else actual >= float(e["value"])
            d["outcome"] = f"{'held' if ok else 'MISSED'} (actual {actual:.2f})"
        done.append(d)
    return rows, done

def brief(s, why, past):
    """pure but for the time format: the one page."""
    import forecast, gov_rules, usage_entities
    gv, v, r, c = s["gv"], s.get("view"), s.get("rates"), s["credit"]
    out = [f"GOVERNOR PAGE {_il(s['now'])} (Israel). Woken by: {why}", "",
           "WEEK  " + forecast.line(v), f"RESET {_il(s['reset'])}" if s.get("reset") else "RESET unknown"]
    out.append(f"OWNER'S BUSY DAYS, points kept per day: {s.get('busy_days') or 'unknown'} (already in the forecast and the daily limit; their work comes first)")
    out.append("THEIR OWN USE BY DAY (points of the week, not the factory): " + ((s.get("owner") or {}).get("history") or "none recorded yet"))
    if (s.get("owner") or {}).get("idle"): out.append("THEY ARE NOT USING THE PLAN NOW: most of today's margin is already released to the factory.")
    a = gv.get("auto") or {}
    if a: out.append(f"TODAY allowance {a.get('limit', 0):.1f}% of the week, used {a.get('used', 0):.1f}%, {a.get('hours_left', 0):.1f} h left in this day")
    if r: out.append("BURN BY CAUSE (last 24 h, %/h): " + ", ".join(f"{k} {x:.2f}" for k, x in (r.get("by_cause") or {}).items())
                     + f"; one busy lane-hour {r['cost']:.2f}; average busy {r.get('busy', 0):.1f}; {r.get('source')}")
    top = {}
    for x in s["rows"]:
        e = str(x.get("entity") or "").split("/")[0]
        top[e] = top.get(e, 0.0) + (x.get("week_pct") or 0.0)
    out.append("TOP USERS (24 h, % of week): " + (", ".join(f"{e} {p:.2f}" for e, p in sorted(top.items(), key=lambda kv: -kv[1])[:8]) or "unknown"))
    out.append("LONG CONTROL SESSIONS count as 'control': they burn also with 0 lanes; the only lever here is orch_notes_minutes.")
    share = "unknown" if c["share"] is None else f"{c['share'] * 100:.0f}%"
    out.append(f"REVIEWS (6 h): {c['reviews']}, on the API credit {c['credit']} ({share}); credit left for runs: {'yes' if c['balance_left'] else 'no or lane off'}"
               + (f"; most common reason for the plan: {c['skip']}" if c["skip"] else "") + (" -> STALLED" if c["stalled"] else " -> daily cap reached (by design, reviews run on the plan)" if c.get("cap_reached") else ""))
    out.append(f"LANES allowed {gv.get('lanes', '?')}, ready issues {gv.get('ready', '?')}, rule now: {gv.get('lane_rule') or gv.get('rule') or '?'}")
    out.append("ALARMS: " + (", ".join(s["alarms"]) or "none"))
    out += ["RULES AND CHANGED PARAMETERS IN FORCE:"] + (gov_rules.lines(s["rules"], s["now"], _il) or ["  none"])
    opts = options(s)
    if opts: out += [f"OPTIONS (week % at the reset if that many lanes stay busy all the way; target {s['target']:.0f}%):",
                     "  " + ", ".join(f"{n} lanes -> {p:.0f}%" for n, p in opts)]
    out += blocks(s)
    out += ["EARLIER DECISIONS (newest last):"] + ([f"  {_il(d['at'])}: {'; '.join(d.get('results') or []) or 'no action'} | expected {_expect(d)} -> {d.get('outcome') or 'not due yet'}"
                                                    for d in past[-5:]] or ["  none"])
    out += [f"LONGEST TIME OF ONE ACTION (anything else is refused): a rule: hours above 0 and at most {s.get('rule_max_h', 24):g}; a param: hours above 0 and at most {gov_rules.PARAM_MAX_H:g}; for longer, set it again later.",
            "PARAMETERS YOU MAY SET (range, meaning):"] + [f"  {k}: {lo:g}..{hi:g}, {what}" for k, (lo, hi, what) in gov_rules.PARAMS.items()]
    return "\n".join(out)

def _expect(d):
    e = d.get("expect") or {}
    return f"{e.get('metric')} {e.get('op')} {e.get('value')}" if e.get("metric") else "nothing"

PROMPT = """You are the usage governor of a software factory that runs on a weekly plan budget. Read the page, compare the options, decide, answer. FREE TO TALK (#3205, standing rule): answer any message within 2 minutes; scans, fixes and checks run in background sub-agents (docs/agents/free-to-talk.md).
Goal: the week MUST end at the target (100 %): what is left at the reset is lost. Not used up early either (work stops). Plan before the reset and ramp
up after it; when the forecast is under the target near the end, speed up.
The owner's own work comes first: read their use by day; raise margin_scale when they use more than is kept, lower it only when the history
clearly shows less.
Hard rules: quality first: never ask for a weaker model or less effort. Never park or stop work. Owner orders stay. Doing nothing is a good answer
when the forecast is near the target: do not act to look busy. Prefer one small, short action over a big long one. Learn from MISSED expectations
(calibrate base_scale / cost_scale when the forecast itself was wrong).
Answer with ONE JSON object and nothing else:
{"assessment": "<2 plain sentences: what is going on and why you choose this>",
 "actions": [ {"type":"rule","kind":"cap"|"boost","lanes":N,"hours":H,"reason":"..."},
              {"type":"param","name":"...","value":X,"hours":H,"reason":"..."},
              {"type":"remove_rule","id":N}, {"type":"reset_param","name":"..."},
              {"type":"note","text":"<one finding for the orchestrator, e.g. a cause that needs code or a person>"} ],
 "expect": {"metric":"week_pct"|"week_projected"|"credit_share"|"lanes", "op":"<="|">=", "value":X, "in_hours":H}}
Workers off for more than a day (budget 0) while week budget remains is a failure, not the design: lower on_share / off_share (ranges on the page, start above stop) for a short time so a worker runs again.
"actions" may be empty; "expect" is always given (what you expect to see, so it can be checked).

"""

def parse(out):
    """pure: the first JSON object of the answer, or None."""
    t = out or ""; i, j = t.find("{"), t.rfind("}")
    if i < 0 or j <= i: return None
    try: d = json.loads(t[i:j + 1])
    except ValueError: return None
    return d if isinstance(d, dict) and isinstance(d.get("actions"), list) else None

def apply_actions(actions, st, now, week_reset, cfg, c):
    """pure: -> (new rules state, result lines, notes). Only the five action types; everything else is refused."""
    import gov_rules as G
    floor, ceil, max_h = int(cfg.get("governor_floor", 1)), int(cfg.get("governor_ceiling", 24)), float(cfg.get("governor_cap_max_h", 24))
    results, notes = [], []
    for k, a in enumerate(actions):
        if k >= int(c["max_actions"]): results.append(f"refused: more than {int(c['max_actions'])} actions"); break
        a = a if isinstance(a, dict) else {}
        t = a.get("type")
        if t == "rule": st, _, text = G.add_rule(st, a.get("kind"), a.get("lanes"), a.get("hours"), a.get("reason"), G.GOVERNOR, now, week_reset, floor, ceil, max_h)
        elif t == "param": st, _, text = G.set_param(st, a.get("name"), a.get("value"), a.get("hours"), a.get("reason"), G.GOVERNOR, now, week_reset)
        elif t == "remove_rule": st, _, text = G.remove_rule(st, a.get("id"), G.GOVERNOR, now)
        elif t == "reset_param": st, _, text = G.reset_param(st, a.get("name"), G.GOVERNOR, now)
        elif t == "note": notes.append(" ".join(str(a.get("text") or "").split())[:300]); continue
        else: text = f"refused: the governor has no action {t!r}"
        results.append(text + (f" ({a.get('reason')})" if text.startswith("applied") else ""))
    return st, results, notes

# ---------- the run ----------
def command(c):
    import shutil
    return model_pins.pin([shutil.which("claude") or "claude", "-p", "--model", str(c["model"]), "--effort", str(c["effort"]), "--no-session-persistence", "--tools", "",
            "--strict-mcp-config", "--output-format", "json"])

def ask(text, c):
    """-> (ok, answer or why). Plan usage only: the API key variables are taken out of the child's environment. Never in a test."""
    if os.environ.get("OREN_TEST"): return False, "no model call in a test"
    import runner as R, usage_entities as UE
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    UE.log_start("governor", c["model"])
    try: p = subprocess.run(command(c), input=text, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=float(c["timeout_s"]),
                            cwd=tempfile.gettempdir(), env=env, creationflags=R.no_window())
    except subprocess.TimeoutExpired: return False, "timeout"
    except OSError as e: return False, f"could not start claude: {e!r}"
    if p.returncode: return False, f"claude exit {p.returncode}"
    return True, UE.unwrap(p.stdout or "", "governor", c["model"])

def load_decisions(runs=None): return _jsonl(Path(runs or RUNS) / DECISIONS)

def save_decisions(rows, runs=None):
    _write(Path(runs or RUNS) / DECISIONS, "".join(json.dumps(d, ensure_ascii=False) + "\n" for d in rows[-KEEP:]))

def run(trigger="by hand", runs=None, cfg=None, now=None, asker=None, tell=None, snap=None):
    """One check: page -> model -> bounded actions -> record -> report. -> the decision record, or None when the model gave nothing usable."""
    runs = Path(runs or RUNS); now = now or time.time()
    if cfg is None:
        import localcfg; cfg = localcfg.load(HERE)
    import gov_rules
    c = settings(cfg); s = snap or snapshot(runs, cfg, now)
    mem = _json(runs / STATE)
    rows, checked = check(load_decisions(runs), s, now)
    page = brief(s, trigger, rows)
    _write(runs / BRIEF, page)
    mem["running_since"] = now; _write(runs / STATE, json.dumps(mem))
    ok, out = (asker or ask)(PROMPT + page, c)
    answer = parse(out) if ok else None
    if answer is None:      # the run counts for the brakes, but nothing is marked as seen: the hooks fire again after the gap
        mem.update(last_run=now, running_since=None, runs=[t for t in mem.get("runs") or [] if now - t < 86400] + [now],
                   last_error=out if not ok else "the answer was not the JSON asked for")
        _write(runs / STATE, json.dumps(mem)); save_decisions(rows, runs)
        return None
    mem = remember(mem, s, fired(s, mem, c), now)
    st, results, notes = apply_actions(answer["actions"], gov_rules.load(runs), now, s["reset"], cfg, c)       # loaded again: the owner may have acted meanwhile
    gov_rules.save(st, runs)
    e = answer.get("expect") if isinstance(answer.get("expect"), dict) else {}
    hours = min(48.0, max(1.0, _num(e.get("in_hours")) or float(c["every_h"])))
    rec = {"at": now, "trigger": trigger, "assessment": " ".join(str(answer.get("assessment") or "").split())[:500], "results": results, "notes": notes,
           "expect": e, "check_at": now + hours * 3600, "reset": s["reset"], "forecast": s["view"]["recent"] if s.get("view") else None, "outcome": None}
    save_decisions(rows + [rec], runs)
    mem["last_ok"] = now; mem.pop("last_error", None); _write(runs / STATE, json.dumps(mem))
    applied = [x for x in results if not x.startswith("refused")]
    missed = [d for d in checked if str(d.get("outcome")).startswith("MISSED")]
    if applied or notes or missed:
        text = (f"governor agent ({trigger}): " + "; ".join(applied + [f"note: {n}" for n in notes] +
                [f"missed expectation of {_il(d['at'])}: {_expect(d)} {d['outcome']}" for d in missed]) + ". Undo: python3 tools/runner/governor.py status shows each rule.")
        if tell is None:
            import runner as R
            tell = R.tell_orchestrator
        try: tell(text)
        except Exception: pass
    return rec

def _spawn(trigger):
    if os.environ.get("OREN_TEST"): return
    import runner as R
    subprocess.Popen([sys.executable, str(HERE / "gov_agent.py"), "run", "--trigger", trigger], cwd=str(HERE.parent.parent),
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, creationflags=R.no_window())

def tick(now, runs=None, cfg=None, alarm=None, log=lambda m: None, spawn=None, snap=None):
    """Watchdog hook: a hook fired and the brakes allow it -> start one run in its own process. ONE alarm when no good run for silent_h. -> hook names or []."""
    runs = Path(runs or RUNS); c = settings(cfg)
    if not c["enabled"]: return []
    mem = _json(runs / STATE)
    week = snap["week"] if snap else _num(_json(runs / "governor.json").get("week_pct"))
    if week is None:                                                # no usage reading: nothing to judge, and the silence clock starts again
        mem["first_seen"] = now; _write(runs / STATE, json.dumps(mem)); return []
    if not mem.get("first_seen"): mem["first_seen"] = now; _write(runs / STATE, json.dumps(mem))
    silent = False
    def silent_alarm():      # #4014: before snapshot(): an error there must not hide this alarm
        nonlocal silent
        if silent or not alarm or now - max(mem.get("last_ok") or 0, mem["first_seen"]) <= float(c["silent_h"]) * 3600: return
        silent = True
        alarm("GOVERNOR-AGENT-SILENT", "gov_agent", f"No good governor-agent run for {float(c['silent_h']):g} h" +
              (f" (last problem: {mem['last_error']})" if mem.get("last_error") else "") + ". Fix: python3 tools/runner/gov_agent.py run, and read watchdog.log")
    try: s = snap or snapshot(runs, cfg, now)
    except Exception as e:
        silent_alarm(); log(f"governor agent: snapshot failed ({e!r})"); return []
    since = off_since(mem, s)       # #3994: workers off more than a day while budget remains -> one alarm a day to the orchestrator
    if since != mem.get("off_since") or since is None and "off_alarmed" in mem:
        mem["off_since"] = since
        if since is None: mem.pop("off_alarmed", None)
        _write(runs / STATE, json.dumps(mem))
    text = off_alarm(mem, now, c, s["reset"])
    if text and alarm:
        alarm("GOV-WORKERS-OFF", "gov_agent", text); mem["off_alarmed"] = now; _write(runs / STATE, json.dumps(mem))
    silent_alarm()
    last = mem.get("alarm_last") or {}       # #5700: every tick keeps the 24 h clock of a known alarm running (an unknown one waits for a run: the brakes must not swallow it)
    still = {a: now for a in s["alarms"] if now - last.get(a, 0) < ALARM_QUIET_S}
    if still: mem["alarm_last"] = {**last, **still}; _write(runs / STATE, json.dumps(mem))
    if may_run(mem, now, c): return []
    hits = fired(s, mem, c)
    if not hits: return []
    mem["woke_for"] = new_alarms(s, mem)
    mem["running_since"] = mem["last_start"] = now; _write(runs / STATE, json.dumps(mem))
    why = "; ".join(r for _, _, r in hits)
    log(f"governor agent starts: {why}")
    (spawn or _spawn)(why)
    return [n for n, _, _ in hits]

TALK = ("You are the usage governor of this factory, woken by the owner to talk and calibrate. Their words: \"{quote}\". First read the page {page} "
        "(and `python3 tools/runner/governor.py status`), then answer in short plain words and propose one choice with its forecast. Change things only with "
        "`python3 tools/runner/governor.py rule cap|boost <lanes> --for <hours> --reason \"..\"`, `rule remove <id>`, `param set <name> <value> --for <hours> --reason \"..\"`, "
        "`param reset <name>`. When the owner told you to, add --quote \"<their exact words>\" (it is then their rule); never invent a quote. Never change a model, "
        "an effort, settings or permissions, never use a paid API, never park their orders, never stop running work."
        " FREE TO TALK (#3205, standing rule): answer any message within 2 minutes; scans, fixes and checks run in background sub-agents (docs/agents/free-to-talk.md).")

# #2966: edits the talk tab may never make, as launch flags (not a file on disk): `.claude`, every CLAUDE.md, the runner config and its local override.
# Only the edit tools: reading the page and running governor.py stay open. A shell command can still change a file (docs/governor.md).
_DENIED = ("**/.claude/**", "**/CLAUDE.md", "**/CLAUDE.local.md", "**/tools/runner/config.*")      # config.* = the runner config and its local override (no file name literal: #1837 reader check)
TALK_DENY = [f"{t}({p})" for t in ("Edit", "Write", "NotebookEdit") for p in _DENIED]

def talk(quote, runs=None, cfg=None, run_cmd=None, page=None):
    """The owner wakes the governor: a Herdr tab `governor` (Opus) with the page. Needs their own words (#608). -> (ok, one line)."""
    runs = Path(runs or RUNS)
    if not (quote or "").strip(): return False, "refused: --quote with the owner's own words is needed"
    if cfg is None:
        import localcfg; cfg = localcfg.load(HERE)
    c = settings(cfg)
    text = page or brief(snapshot(runs, cfg), "the owner", load_decisions(runs))
    _write(runs / BRIEF, text)
    import runner as R, term_adapter as TA
    space = ""
    if run_cmd is None:
        import recover
        run_cmd = lambda cmd: R.hc(*cmd[1:], timeout=30)      # #4996: cmd starts with term_adapter.CMD
        try: space = recover.pick_space(recover.spaces(R), recover.control_space(R))
        except Exception: space = ""
    cmd = model_pins.pin([TA.CMD, "run", "--bg", "--outlive-parent", "--no-parent", "--name", "governor", "--cwd", str(HERE.parent.parent), "--label", "role=governor",
           *(["--label", f"herdr.space={space}"] if space else []), "claude", "--model", str(c["model"]), "--effort", str(c["effort"]),
           "--disallowedTools=" + ",".join(TALK_DENY), TALK.format(quote=" ".join(quote.split()), page=str(runs / BRIEF).replace("\\", "/"))])
    rc = run_cmd(cmd)[0]
    return (True, "the governor is open in the Herdr tab `governor`") if rc == 0 else (False, f"could not open the tab (hc run rc={rc}); is one already open?")

def main(argv):
    if argv[:1] == ["brief"] and len(argv) == 1:
        import localcfg
        print(brief(snapshot(cfg=localcfg.load(HERE)), "by hand", load_decisions())); return 0
    if argv[:1] == ["decisions"] and len(argv) == 1:
        for d in load_decisions()[-10:]: print(f"{_il(d['at'])} [{d.get('trigger')}] {d.get('assessment')} | {'; '.join(d.get('results') or []) or 'no action'} | expected {_expect(d)} -> {d.get('outcome') or 'not due yet'}")
        return 0
    if argv[:1] == ["run"] and (len(argv) == 1 or (len(argv) == 3 and argv[1] == "--trigger")):
        rec = run(argv[2] if len(argv) == 3 else "by hand")
        if rec is None: print("no decision: " + str(_json(RUNS / STATE).get("last_error"))); return 1
        print(rec["assessment"]); print("\n".join(rec["results"] or ["no action"])); return 0
    if argv[:1] == ["talk"] and len(argv) == 3 and argv[1] == "--quote":
        ok, line = talk(argv[2]); print(line); return 0 if ok else 2
    print("usage: gov_agent.py brief | run [--trigger <text>] | talk --quote \"<owner words>\" | decisions"); return 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
