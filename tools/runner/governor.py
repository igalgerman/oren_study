"""#2414 governor decision log. ONE line per governor decision in .runs/governor.log (JSON per line), one extra line per change of the allowed lanes,
and `python3 tools/runner/governor.py log --last 2h` prints them in plain words (the inspector reads this; no GraphQL, no gh).
Pure formatting; file IO only in write()/read(). Never raises into the runner. Owner knobs (config.toml, owner override, all documented in docs/governor.md):
governor_floor, governor_ceiling, usage_pace_daily (target). A manual cap (override.json) always has an expiry (until / until_reset / until_merged)."""
from __future__ import annotations
import json, os, re, sys, time
from pathlib import Path
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from shapes import GovernorState

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
EVERY_S = 300           # at least one line every 5 min (the watchdog calls tick() when the runner pass did not)
KEEP = 20000            # lines kept in the file
OVER_AFTER_S = 15 * 60  # #2461: running above allowed this long -> one alarm
OVER_EVERY_S = 3600     # ... and at most one per period

def _commit():
    try:
        import subprocess
        r = subprocess.run(["git", "rev-parse", "--short=9", "HEAD"], cwd=str(HERE), capture_output=True, text=True, encoding="utf-8", timeout=10, creationflags=__import__("runner").no_window())
        return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else "unknown"
    except Exception: return "unknown"
COMMIT, LOADED = _commit(), time.time()     # #2461: the watchdog hot-reloads modules; these are fixed when THIS copy was loaded

def stamp():
    """#2461: 'governor 1a2b3c4d5 loaded 21:16' for the state line."""
    try: t = time.strftime("%H:%M", time.localtime(LOADED))
    except Exception: t = "?"
    return f"governor {COMMIT} loaded {t}"

def extra_in_use(types, express_lanes):
    """#2461 pure: the extra (express / P0) lanes really in use, at most the express_lanes limit."""
    return max(0, min(int((types or {}).get("express", 0)), int(express_lanes or 0)))

def burn_by_role(rows):
    """#2461 pure: usage_entities rows -> {role: week %}; '#12 worker' -> worker, 'inspector/sub:x' -> inspector. Neutral numbers only."""
    out = {}
    for r in rows or []:
        e = re.sub(r"^#\d+\s+", "", str(r.get("entity") or "")).split("/")[0].strip() or "other"
        out[e] = round(out.get(e, 0.0) + (r.get("week_pct") or 0.0), 3)
    return out

def over_alarm(allowed, running, labels, extra, st, now):
    """#2461 pure: running above allowed + the extra lanes in use for OVER_AFTER_S -> (text, st); once per OVER_EVERY_S. text None = no alarm."""
    st = dict(st or {}); cap = int(allowed) + int(extra)
    if int(running) <= cap: st.pop("since", None); return None, st
    st.setdefault("since", now)
    if now - st["since"] < OVER_AFTER_S or now - st.get("sent", -OVER_EVERY_S) < OVER_EVERY_S: return None, st
    st["sent"] = now
    return (f"Running work is above the allowed lanes for {(now - st['since']) / 60:.0f} min: allowed {allowed}" + (f" plus {extra} extra (express) in use" if extra else "") +
            f", running {running}: " + ", ".join(f"#{n}" for n in labels) + ". Fix: check the governor line (governor.py log --last 2h); the governor gates only new starts"), st

def _il(ts):
    sys.path.insert(0, str(HERE))
    import israel_time; return israel_time.fmt(ts)

def _cap(ov, now):
    """-> (text, expiry text) of the active manual cap, or ('none', '')."""
    if not isinstance(ov, dict) or not ov.get("mode"): return "none", ""
    name = f"{ov.get('mode')} {ov.get('n')}" if ov.get("n") is not None else str(ov.get("mode"))
    if ov.get("until_merged"): exp = "when " + ", ".join("#%s" % n for n in ov["until_merged"]) + " are merged"
    elif ov.get("until"):
        try: exp = "at " + _il(float(ov["until"]))
        except (TypeError, ValueError): exp = "at ?"
    elif ov.get("until_reset"): exp = "at the weekly reset"
    else: exp = "NO EXPIRY (a cap must have one)"
    return name, exp

def entry(gv: GovernorState, now, running=None, override=None, why_diff=None, burn=None, express_lanes=0):
    """pure: the governor decision dict `gv` -> one log record. running = {"labels": [...], "types": {"new": n, "review": n, "fix": n, "express": n}}."""
    running = running or {}
    types = {k: int((running.get("types") or {}).get(k, 0)) for k in ("new", "review", "fix", "express")}
    allowed = 0 if gv.get("stop") else int(gv.get("lanes") or 0)
    cost = gv.get("cost") or {}
    cap, exp = _cap(override, now)
    hours = gv.get("hours")
    wp = gv.get("week_pct")
    need = gv.get("plan_need", gv.get("need"))                          # the governor's own figure (includes the reserve), never recomputed
    formula = gv.get("formula_lanes")              # the count after the core plan / measured-cost step, before any gate, cap or floor
    rule = gv.get("lane_rule") or gv.get("rule") or str(gv.get("why", ""))[:120]
    if why_diff is None:
        why_diff = "formula unknown (no formula count in this decision)" if formula is None else "same as the formula" if formula == allowed else \
            f"formula {formula}, allowed {allowed}: {rule}"
    cg = gv.get("ci_gate") or {}
    nrun = int(running["working"]) if running.get("working") is not None else int(sum(types.values()) or running.get("n", 0))   # #2614: the one working count wins over pipeline runs
    ex = min(types["express"], max(0, nrun - allowed))
    p0 = {"extra": ex, "of": int(express_lanes or 0), "labels": list(running.get("labels") or [])} if ex > 0 and express_lanes else None
    return {"burn_by_role": dict(burn or {}), "over_p0": p0, **{"at": now, "time": _il(now), "kind": "tick", "week_pct": wp, "hours_left": hours, "need_pct_h": need, "target_pct": gv.get("plan_target", gv.get("c")), "reserve_pct": gv.get("plan_reserve", gv.get("reserve")),    # #2995: auto lanes: the target they aim at (goal - reserve), not the core plan's C
            "cost_per_lane_h": cost.get("per_agent_h", gv.get("b")), "cost_src": "measured" if cost.get("per_agent_h") is not None else (gv.get("rates") or {}).get("source") or ("fit" if gv.get("fit") else "prior"),
            "formula_lanes": formula, "cap": cap, "cap_expiry": exp,
            "ci_gate": cg.get("reason") or "open", "allowed": allowed, "running": nrun, "zero": (gv.get("budget_zero") or {}).get("text"),      # #3501: why 0 workers and until when
            "running_labels": list(running.get("labels") or []), "types": types, "rule": rule, "why_diff": why_diff, "stop": bool(gv.get("stop"))}}

def change(old, new, rule, now, note=""):
    return {"at": now, "time": _il(now), "kind": "change", "old": old, "new": new, "rule": rule, **({"note": note} if note else {})}

def write(rec, runs=None):
    """append one record (None-safe, never raises)."""
    try:
        runs = Path(runs or RUNS); runs.mkdir(exist_ok=True)
        f = runs / "governor.log"
        lines = []
        try: lines = f.read_text(encoding="utf-8").splitlines()[-KEEP:]
        except OSError: pass
        lines.append(json.dumps(rec, ensure_ascii=False))
        f.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except Exception: pass

def log_decision(gv: GovernorState, now, running=None, override=None, runs=None, burn=None, express_lanes=0, note=""):
    """the runner's hook: the tick line, and a separate change line when the allowed lanes differ from the LAST LOGGED allowed
    (not from governor.json lanes: a stop has allowed 0 while lanes stay, which wrote a false change every pass)."""
    rec = entry(gv, now, running, override, burn=burn, express_lanes=express_lanes)
    prev = [x["allowed"] for x in read(runs) if x.get("kind") == "tick"]
    write(rec, runs)
    if prev and prev[-1] != rec["allowed"]:
        write(change(prev[-1], rec["allowed"], rec["rule"], now, note if rec["allowed"] == 0 else ""), runs)

def read(runs=None):
    out = []
    try:
        for l in (Path(runs or RUNS) / "governor.log").read_text(encoding="utf-8").splitlines():
            try: out.append(json.loads(l))
            except ValueError: pass
    except OSError: pass
    return out

def last_at(runs=None):
    r = [x["at"] for x in read(runs) if x.get("kind") == "tick"]
    return r[-1] if r else 0

def tick(now, runs=None, running=None):
    """watchdog hook: when no line was written for EVERY_S, write one from .runs/governor.json (the last decision). -> True when written."""
    runs = Path(runs or RUNS)
    if now - last_at(runs) < EVERY_S: return False
    try:
        gv = json.loads((runs / "governor.json").read_text(encoding="utf-8"))
        try: ov = json.loads((runs / "override.json").read_text(encoding="utf-8"))
        except (OSError, ValueError): ov = None
        if not obeyed(ov, gv=gv): ov = None
        write(entry(gv, now, running, ov), runs); return True
    except Exception: return False

def need_formula(r):
    """#2630: the check-it-yourself text for the need figure: the target really used, its reserve, (target - used) / hours left, and what base burn + tail take off."""
    t, w, h, n = r.get("target_pct"), r.get("week_pct"), r.get("hours_left"), r.get("need_pct_h")
    if n is None: return "needs ?%/h"
    if None in (t, w, h) or not h: return f"needs {max(n, 0):.2f}%/h for lanes (target not logged)"
    res = r.get("reserve_pct") or 0; allh = (t - w) / h
    tgt = f"target {t:.0f}%" + (f" (99% minus {res:.0f}% reserve)" if abs(t + res - 99) < 0.5 and res else "")
    return f"needs {max(n, 0):.2f}%/h for lanes ({tgt}: ({t:.0f} - {w:.0f}) / {h:.0f} h = {allh:.2f}%/h in all, minus {allh - n:.2f} for base burn and the tail)"

def plain(r):
    """pure: one record -> a plain sentence."""
    if r.get("kind") == "change":
        return f"{r['time']}  CHANGE: allowed lanes {r['old']} -> {r['new']} because {r['rule']}" + (f" ({r['note']})" if r.get("note") else "")
    if r.get("kind") == "ask":
        return f"{r['time']}  ASK {r.get('cmd', 'ask')}: {r.get('text', '')} (owner quote: \"{r.get('quote', '')}\") -> {r['answer']}"
    f = lambda v, p="{:.1f}": "?" if v is None else p.format(v)
    t = r["types"]
    return (f"{r['time']}  week {f(r['week_pct'], '{:.0f}')}% used, {f(r['hours_left'], '{:.0f}')} h left, {need_formula(r)}; "
            f"one busy lane-hour costs {f(r['cost_per_lane_h'], '{:.2f}')}% ({r['cost_src']}); formula wants {f(r['formula_lanes'], '{:.0f}')} lanes; "
            f"cap: {r['cap']}" + (f" (ends {r['cap_expiry']})" if r["cap_expiry"] else "") + f"; CI/merge gate: {r['ci_gate']}; "
            f"ALLOWED {r['allowed']}" + (" (STOP)" if r.get("stop") else "") + f", running {r['running']} (new {t['new']}, review {t['review']}, fix {t['fix']}, express {t['express']})"
            + (f" [{', '.join('#%s' % x for x in r['running_labels'])}]" if r["running_labels"] else "") + f"; {r['why_diff']}"
            + (f"; over allowed by P0 rule: {r['over_p0']['extra']} of the {r['over_p0']['of']} extra lanes (express_lanes), " + ", ".join("#%s" % x for x in r['over_p0']['labels']) if r.get("over_p0") else "")
            + ("; burn by role (% of week, 24 h): " + ", ".join(f"{k} {v:.1f}%" for k, v in sorted(r["burn_by_role"].items(), key=lambda kv: -kv[1])) if r.get("burn_by_role") else ""))

def parse_span(s):
    m = re.fullmatch(r"(\d+)\s*([mhd])", (s or "").strip())
    if not m: raise ValueError(f"bad span {s!r}: use e.g. 30m, 2h, 1d")
    return int(m.group(1)) * {"m": 60, "h": 3600, "d": 86400}[m.group(2)]

def hourly(now, runs=None):
    """the hourly lanes line (watchdog log) from this log: allowed, running, reason, projection. '' when the log is empty."""
    ticks = [x for x in read(runs) if x.get("kind") == "tick"]
    if not ticks: return ""
    r = ticks[-1]; proj = ""
    try:
        gv = json.loads((Path(runs or RUNS) / "governor.json").read_text(encoding="utf-8"))
        if gv.get("week_projected") is not None: proj = f"; week projected {gv['week_projected']:.0f}%"
    except (OSError, ValueError): pass
    return f"lanes {r['running']} running, {r['allowed']} allowed: {r['why_diff']}" + proj

def obeyed(ov, cfg=None, gv: GovernorState | None = None) -> bool:
    """#2873: does the governor pass act on this override.json? Under automatic lanes only a bounded `governor.py cap` counts, except when the
    pass fell back from the automatic count and did apply it (the decision `gv` then carries `override`)."""
    if not isinstance(ov, dict) or ov.get("mode") in (None, "normal") or (gv or {}).get("override"): return True
    cfg = _cfg() if cfg is None else cfg
    return not cfg.get("auto_lanes", True) or ov.get("by") == "governor_ask"

def extras(now, runs=None):
    """#2875: the one forecast, the rules and changed parameters in force, and the governor agent's last decision."""
    runs = Path(runs or RUNS); out = []
    try:
        import forecast, gov_rules
        gv = json.loads((runs / "governor.json").read_text(encoding="utf-8")) if (runs / "governor.json").is_file() else {}
        r, w, reset = gv.get("rates"), gv.get("week_pct"), gv.get("week_reset")
        cfg = _cfg()
        target = float(cfg.get("auto_week_goal", 99)) - gov_rules.param("reserve", float(cfg.get("auto_week_reserve", 3)), now, runs)
        import ready_hold; ol = ready_hold.owner_line_cached()      # #3118: the owner's one line (same split as the queue and the idle alarm)
        if ol: out.append("  ready now: " + ol)
        out.append("  forecast: " + forecast.line(forecast.view(w, reset, now, r, target, gv.get("owner_kept") or 0.0), r).replace("forecast: ", ""))
        import away; al = away.line(now, _il, runs)
        if al: out.append(al)
        import owner_days
        out.append("  kept for your busy days (points of the week per day): " + owner_days.line(owner_days.load(runs), cfg))
        lines = gov_rules.lines(gov_rules.load(runs), now, _il)
        out += (["  rules and changed parameters (remove: governor.py rule remove <id> | param reset <name>):"] + ["  " + x for x in lines]) if lines else ["  rules: none"]
        import gov_agent
        d = gov_agent.load_decisions(runs)
        if d:
            x = d[-1]
            out.append(f"  governor agent, last check {_il(x['at'])} ({x.get('trigger')}): {x.get('assessment')} | {'; '.join(x.get('results') or []) or 'no action'}")
        else: out.append("  governor agent: no check yet")
    except Exception as e: out.append(f"  forecast and rules unreadable ({type(e).__name__})")
    return out

def status(now, runs=None):
    """#2411: the read command: the hourly line first, then the numbers (lanes, cap + expiry, week, hours left, pace for 99 %, reason). No gh, no GraphQL."""
    head = hourly(now, runs)
    if not head: return "\n".join(["no governor line yet"] + extras(now, runs))
    r = [x for x in read(runs) if x.get("kind") == "tick"][-1]
    f = lambda v, p: "?" if v is None else p.format(v)
    try:
        ov = json.loads((Path(runs or RUNS) / "override.json").read_text(encoding="utf-8"))
        cap, exp = _cap(ov, now)     # live: a cap set after the last tick shows at once
        try: gv = json.loads((Path(runs or RUNS) / "governor.json").read_text(encoding="utf-8"))
        except (OSError, ValueError): gv = None
        if not obeyed(ov, gv=gv): cap, exp = f"none (override.json '{cap}' is ignored: lanes are automatic; use governor.py rule)", ""      # #2873
    except (OSError, ValueError): cap, exp = r["cap"], r["cap_expiry"]
    r = {**r, "cap": cap, "cap_expiry": exp}
    return head + "\n" + (f"  lanes: {r['allowed']} allowed, {r['running']} running" + (" (STOP)" if r.get("stop") else "") + "\n"
            f"  cap: {r['cap']}" + (f" (ends {r['cap_expiry']})" if r["cap_expiry"] else "") + "\n"
            f"  week {f(r['week_pct'], '{:.0f}')}% used, {f(r['hours_left'], '{:.0f}')} h left; {need_formula(r)}\n"
            + (f"  0 workers: {r['zero']}\n" if r.get("zero") else "") +
            f"  reason: {r['rule']} ({r['why_diff']})\n" + "\n".join(extras(now, runs)))

def _cfg():
    try:
        import localcfg; return localcfg.load(HERE)
    except Exception: return {}

def ask(argv, now, runs=None):
    """#2411: `ask "<text>" --quote Q` (logged only) or `cap <n> --for <hours> --reason R --quote Q` (a lane cap in override.json, always with an expiry).
    The inspector runs it ONLY with an exact owner quote. Bounds from config.toml (governor_floor..governor_ceiling, governor_cap_max_h, default 24); the owner override stays config.toml.
    Every call is one audit line (kind ask) with its answer; refused says why. No paid API, no settings or permissions edit. -> (exit code, text)"""
    runs = Path(runs or RUNS); cmd = argv[0]; opts, pos, i = {}, [], 1
    while i < len(argv):
        if argv[i] in ("--quote", "--for", "--reason") and i + 1 < len(argv): opts[argv[i][2:]] = argv[i + 1]; i += 2
        elif argv[i].startswith("--"): return 2, f"unknown flag {argv[i]}"
        else: pos.append(argv[i]); i += 1
    text = " ".join(pos) if cmd == "ask" else f"cap {' '.join(pos)} for {opts.get('for', '?')} h"
    rec = {"at": now, "time": _il(now), "kind": "ask", "cmd": cmd, "text": text, "quote": (opts.get("quote") or "").strip(), "reason": opts.get("reason", ""), "answer": ""}
    def done(answer, rc):
        rec["answer"] = answer; write(rec, runs); return rc, answer
    if not rec["quote"]: return done("refused: an exact owner quote is needed (--quote)", 1)
    if cmd == "ask":
        if not pos: return 2, "usage: governor.py ask \"<text>\" --quote \"<owner words>\""
        return done("logged (no setting changed)", 0)
    cfg = _cfg(); lo, hi, mx = int(cfg.get("governor_floor", 1)), int(cfg.get("governor_ceiling", 24)), float(cfg.get("governor_cap_max_h", 24))
    try: n = int(pos[0]); hours = float(opts["for"])
    except (IndexError, ValueError, KeyError): return done("refused: need a lane number and --for <hours> (a cap always has an expiry)", 1)
    if not opts.get("reason"): return done("refused: --reason is needed", 1)
    if not (0 < hours <= mx): return done(f"refused: hours must be above 0 and at most {mx:g} (governor_cap_max_h)", 1)
    if not (lo <= n <= hi): return done(f"refused: lanes must be between the floor {lo} and the ceiling {hi} (config.toml)", 1)
    try:
        runs.mkdir(exist_ok=True)
        (runs / "override.json").write_text(json.dumps({"mode": "lanes", "n": n, "set": now, "until": now + hours * 3600, "until_reset": False, "by": "governor_ask"}), encoding="utf-8")
    except OSError as e: return done(f"refused: could not write the cap ({e})", 1)
    return done(f"applied: lanes {n} for {hours:g} h (ends {_il(now + hours * 3600)}), inside the core bounds", 0)

USAGE = ("usage: governor.py away on --for <hours> | away off   (workers use the reserve, 2% stays for the owner; ends by itself)\n         governor.py log [--last 2h] | status | ask <text> --quote Q | cap <n> --for <h> --reason R --quote Q\n"
         "       governor.py rule cap|boost|pause <lanes> (pause: 0, owner quote only) --for <h> --reason R [--quote Q] | rule remove <id> [--quote Q] | rule list\n"
         "       governor.py param set <name> <value> --for <h> --reason R [--quote Q] | param reset <name> [--quote Q]")

def rules_cmd(argv, now, runs=None):
    """#2875: the time-limited rules and runtime parameters (gov_rules.py). With --quote (the owner's exact words) it is the OWNER's change, which the
    governor cannot undo; without it, the governor's own (the agent, or a talk session). Other roles use it only with an owner quote. Audited. -> (code, text)"""
    import gov_rules
    runs = Path(runs or RUNS); kind, opts, pos, i = argv[0], {}, [], 1
    while i < len(argv):
        if argv[i] in ("--quote", "--for", "--reason") and i + 1 < len(argv): opts[argv[i][2:]] = argv[i + 1]; i += 2
        elif argv[i].startswith("--"): return 2, f"unknown flag {argv[i]}"
        else: pos.append(argv[i]); i += 1
    st = gov_rules.load(runs)
    if kind == "rule" and pos == ["list"]: return 0, "\n".join(gov_rules.lines(st, now, _il) or ["no rules"])
    quote = (opts.get("quote") or "").strip(); by = gov_rules.OWNER if quote else gov_rules.GOVERNOR
    try: wr = json.loads((runs / "governor.json").read_text(encoding="utf-8")).get("week_reset")
    except (OSError, ValueError): wr = None
    cfg = _cfg(); hours, why = opts.get("for"), opts.get("reason", "")
    if kind == "rule" and len(pos) == 2 and pos[0] in gov_rules.KINDS:
        st, ok, text = gov_rules.add_rule(st, pos[0], pos[1], hours, why, by, now, wr, int(cfg.get("governor_floor", 1)), int(cfg.get("governor_ceiling", 24)),
                                          float(cfg.get("governor_cap_max_h", 24)), quote)
    elif kind == "rule" and len(pos) == 2 and pos[0] == "remove": st, ok, text = gov_rules.remove_rule(st, pos[1], by, now, quote)
    elif kind == "param" and len(pos) == 3 and pos[0] == "set": st, ok, text = gov_rules.set_param(st, pos[1], pos[2], hours, why, by, now, wr, quote)
    elif kind == "param" and len(pos) == 2 and pos[0] == "reset": st, ok, text = gov_rules.reset_param(st, pos[1], by, now, quote)
    else: return 2, USAGE
    if ok:
        try: gov_rules.save(st, runs)
        except OSError as e: ok, text = None, f"refused: could not save ({e})"
    write({"at": now, "time": _il(now), "kind": "ask", "cmd": kind, "text": " ".join(pos), "quote": quote, "reason": why, "answer": text}, runs)
    return (0 if ok else 1), text

def away_cmd(argv, now, runs=None):
    """#3528: `away on --for <hours>` / `away off` (away.py): workers use the reserve, 2% stays for the owner. The orchestrator runs it when the owner says so. -> (code, text)"""
    import away
    runs = Path(runs or RUNS); hours = None
    if len(argv) < 2 or argv[1] not in ("on", "off"): return 2, USAGE
    i = 2
    while i < len(argv):
        if argv[1] == "on" and argv[i] == "--for" and i + 1 < len(argv): hours = argv[i + 1]; i += 2
        else: return 2, f"unknown flag {argv[i]}"
    if argv[1] == "off": ok, text = away.turn_off(runs)
    else:
        try: wr = json.loads((runs / "governor.json").read_text(encoding="utf-8")).get("week_reset")
        except (OSError, ValueError): wr = None
        ok, text = away.turn_on(hours, now, wr, runs)
    write({"at": now, "time": _il(now), "kind": "ask", "cmd": "away", "text": " ".join(argv[1:]), "quote": "", "reason": "", "answer": text}, runs)
    return (0 if ok else 1), text

def main(argv, now=None):
    now = now or time.time()
    if argv[:1] == ["away"]:
        rc, out = away_cmd(argv, now); print(out); return rc
    if argv[:1] == ["status"] and len(argv) == 1: print(status(now)); return 0
    if argv[:1] in (["ask"], ["cap"]):
        rc, out = ask(argv, now); print(out); return rc
    if argv[:1] in (["rule"], ["param"]):
        rc, out = rules_cmd(argv, now); print(out); return rc
    if len(argv) >= 1 and argv[0] == "log":
        span, i = 7200, 1
        while i < len(argv):
            if argv[i] == "--last" and i + 1 < len(argv):
                try: span = parse_span(argv[i + 1])
                except ValueError as e: print(e); return 2
                i += 2
            else: print(USAGE); return 2
        rows = [r for r in read() if r.get("at", 0) >= now - span]
        print("\n".join(plain(r) for r in rows) if rows else "no governor lines in that time"); return 0
    print(USAGE); return 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
