"""#2414 governor decision log. ONE line per governor decision in .runs/governor.log (JSON per line), one extra line per change of the allowed lanes,
and `python3 tools/runner/governor.py log --last 2h` prints them in plain words (the inspector reads this; no GraphQL, no gh).
Pure formatting; file IO only in write()/read(). Never raises into the runner. Owner knobs (config.toml, owner override, all documented in docs/governor.md):
governor_floor, governor_ceiling, usage_pace_daily (target). A manual cap (override.json) always has an expiry (until / until_reset / until_merged)."""
import json, os, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
EVERY_S = 300           # at least one line every 5 min (the watchdog calls tick() when the runner pass did not)
KEEP = 20000            # lines kept in the file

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

def entry(gv, now, running=None, override=None, why_diff=None):
    """pure: the governor decision dict `gv` -> one log record. running = {"labels": [...], "types": {"new": n, "review": n, "fix": n, "express": n}}."""
    running = running or {}
    types = {k: int((running.get("types") or {}).get(k, 0)) for k in ("new", "review", "fix", "express")}
    allowed = 0 if gv.get("stop") else int(gv.get("lanes") or 0)
    cost = gv.get("cost") or {}
    cap, exp = _cap(override, now)
    hours = gv.get("hours")
    wp = gv.get("week_pct")
    need = gv.get("need")                          # the governor's own figure (includes the reserve), never recomputed
    formula = gv.get("formula_lanes")              # the count after the core plan / measured-cost step, before any gate, cap or floor
    rule = gv.get("lane_rule") or gv.get("rule") or str(gv.get("why", ""))[:120]
    if why_diff is None:
        why_diff = "formula unknown (no formula count in this decision)" if formula is None else "same as the formula" if formula == allowed else \
            f"formula {formula}, allowed {allowed}: {rule}"
    cg = gv.get("ci_gate") or {}
    return {"at": now, "time": _il(now), "kind": "tick", "week_pct": wp, "hours_left": hours, "need_pct_h": need,
            "cost_per_lane_h": cost.get("per_agent_h", gv.get("b")), "cost_src": "measured" if cost.get("per_agent_h") is not None else ("fit" if gv.get("fit") else "prior"),
            "formula_lanes": formula, "cap": cap, "cap_expiry": exp,
            "ci_gate": cg.get("reason") or "open", "allowed": allowed, "running": int(sum(types.values()) or running.get("n", 0)),
            "running_labels": list(running.get("labels") or []), "types": types, "rule": rule, "why_diff": why_diff, "stop": bool(gv.get("stop"))}

def change(old, new, rule, now):
    return {"at": now, "time": _il(now), "kind": "change", "old": old, "new": new, "rule": rule}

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

def log_decision(gv, now, running=None, override=None, runs=None):
    """the runner's hook: the tick line, and a separate change line when the allowed lanes differ from the LAST LOGGED allowed
    (not from governor.json lanes: a stop has allowed 0 while lanes stay, which wrote a false change every pass)."""
    rec = entry(gv, now, running, override)
    prev = [x["allowed"] for x in read(runs) if x.get("kind") == "tick"]
    write(rec, runs)
    if prev and prev[-1] != rec["allowed"]:
        write(change(prev[-1], rec["allowed"], rec["rule"], now), runs)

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
        write(entry(gv, now, running, ov), runs); return True
    except Exception: return False

def plain(r):
    """pure: one record -> a plain sentence."""
    if r.get("kind") == "change":
        return f"{r['time']}  CHANGE: allowed lanes {r['old']} -> {r['new']} because {r['rule']}"
    f = lambda v, p="{:.1f}": "?" if v is None else p.format(v)
    t = r["types"]
    return (f"{r['time']}  week {f(r['week_pct'], '{:.0f}')}% used, {f(r['hours_left'], '{:.0f}')} h left, needs {f(r['need_pct_h'], '{:.2f}')}%/h; "
            f"one busy lane-hour costs {f(r['cost_per_lane_h'], '{:.2f}')}% ({r['cost_src']}); formula wants {f(r['formula_lanes'], '{:.0f}')} lanes; "
            f"cap: {r['cap']}" + (f" (ends {r['cap_expiry']})" if r["cap_expiry"] else "") + f"; CI/merge gate: {r['ci_gate']}; "
            f"ALLOWED {r['allowed']}" + (" (STOP)" if r.get("stop") else "") + f", running {r['running']} (new {t['new']}, review {t['review']}, fix {t['fix']}, express {t['express']})"
            + (f" [{', '.join('#%s' % x for x in r['running_labels'])}]" if r["running_labels"] else "") + f"; {r['why_diff']}")

def parse_span(s):
    m = re.fullmatch(r"(\d+)\s*([mhd])", (s or "").strip())
    if not m: raise ValueError(f"bad span {s!r}: use e.g. 30m, 2h, 1d")
    return int(m.group(1)) * {"m": 60, "h": 3600, "d": 86400}[m.group(2)]

def hourly(now, runs=None):
    """the hourly lanes line (Slack + Dot) from this log: allowed, running, reason, projection. '' when the log is empty."""
    ticks = [x for x in read(runs) if x.get("kind") == "tick"]
    if not ticks: return ""
    r = ticks[-1]; proj = ""
    try:
        gv = json.loads((Path(runs or RUNS) / "governor.json").read_text(encoding="utf-8"))
        if gv.get("week_projected") is not None: proj = f"; week projected {gv['week_projected']:.0f}%"
    except (OSError, ValueError): pass
    return f"lanes {r['running']} running, {r['allowed']} allowed: {r['why_diff']}" + proj

def main(argv, now=None):
    now = now or time.time()
    if len(argv) >= 1 and argv[0] == "log":
        span, i = 7200, 1
        while i < len(argv):
            if argv[i] == "--last" and i + 1 < len(argv):
                try: span = parse_span(argv[i + 1])
                except ValueError as e: print(e); return 2
                i += 2
            else: print("usage: governor.py log [--last 2h]"); return 2
        rows = [r for r in read() if r.get("at", 0) >= now - span]
        print("\n".join(plain(r) for r in rows) if rows else "no governor lines in that time"); return 0
    print("usage: governor.py log [--last 2h]"); return 2

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
