"""#1224 System health, build 3 (H13 of docs/design/1068-system-health.md section 8): the scorecard per component, the weekly line and the ONE role event line.
Zero Claude tokens, no LLM, no play data, no kid names (#786). It only READS files that already exist; a measure with no deterministic source today is
listed in the component's `gaps` and shown grey, NEVER guessed.
  COMPONENTS = the section 8 table as data: id, name, measures [{key, label, source, metric | collect+args, dir, ...}], gaps [text].
  - a measure with `metric` uses that health metric's own colour (state.json) and its 7-day baseline (rollup.jsonl);
  - a measure with `collect` is a tiny pure function COLLECT[name](data, lo, hi, **args) -> number | None over plain data (a source file read by
    load_extra); it has no threshold of its own today (grey) and gives only the arrow: this week against the week before (when `dir` says what is worse).
Component colour = the worst colour of its measures (grey ignored unless all are grey). Arrow: "up" = better, "down" = worse, "same", None = no judgement
(not enough history, or a count that is neither good nor bad). A change counts only above max(25 %, a small absolute floor).
Loop time: watchdog.tick() writes its duration to .runs/health/tick.json {ts, s} (write_tick), read as the Watchdog `loop` measure.
Weekly line (Sunday from 08:00 Israel time, once per date): which components got worse and better. Event line: .runs/health/events.jsonl
{ts, kind, role} from the watchdog tell() and the owner answers path, kept 30 days; no text of the note.
Usage: python3 tools/runner/health_score.py --text      (prints the scorecard from the live .runs/health files)"""
import atomic_io as AW
import json, os, re, statistics, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
import health as H
import israel_time as IT

HOUR, DAY = 3600, 86400
EVENTS_KEEP_S = 30 * DAY
REL = 0.25                                  # a change smaller than 25 % is "same"
FLOOR = {"min": 5.0, "h": 0.5, "%": 2.0, "/h": 0.5, "/d": 1.0, "pts": 1.0, "": 0.05}   # ... and smaller than this absolute step (by unit) too
COUNT_FLOOR = 2.0                           # a plain count must move by more than 2
RANK = {"g": 1, "y": 2, "r": 3}

def _m(key, label, source, metric=None, collect=None, dir=None, unit="count", trend=True, **args):
    """One measure. metric = a health metric id; collect = a COLLECT name with its args. dir 'low' = a higher value is worse, 'high' = lower is
    worse, None = neither (shown, no arrow). trend False = a snapshot with no history (no arrow)."""
    return {"key": key, "label": label, "source": source, "metric": metric, "collect": collect, "args": args, "dir": dir, "unit": unit, "trend": trend}

COMPONENTS = [
    {"id": "orchestrator", "name": "Orchestrator", "measures": [
        _m("restarts", "restarts (handoff saves, 7 days)", "handoff.log", collect="handoff_saves", dir="low", role="orchestrator"),
        _m("context", "control sessions alive, context checked", "control_health", metric="I3"),
        _m("notes", "notes sent to it, 7 days", "events.jsonl", collect="events_count", kind="tell", role="orchestrator"),
        _m("answers", "owner answers relayed to it, 7 days", "events.jsonl", collect="events_count", kind="answer", role="orchestrator"),
        _m("usage", "usage share of the day (%)", "usage_by_entity.json", collect="usage_share", unit="%", trend=False, entity="orchestrator")],
     "gaps": ["requests handled and request to action time: no reply signal exists today, the event line counts notes sent only",
              "time to its next sign of life after a note: no deterministic source",
              "routing errors: needs judging (out, no LLM step)"]},
    {"id": "inspector", "name": "Inspector", "measures": [
        _m("answer_time", "owner answer time, median 7 days (h)", "owner_q", metric="O2"),
        _m("report_issues", "issues filed from owner reports, 7 days", "ghcache", collect="owner_report_issues"),
        _m("restarts", "restarts (handoff saves, 7 days)", "handoff.log", collect="handoff_saves", dir="low", role="inspector"),
        _m("usage", "usage share of the day (%)", "usage_by_entity.json", collect="usage_share", unit="%", trend=False, entity="inspector")],
     "gaps": ["mistakes caught by others: needs judging (out)"]},
    {"id": "inbox", "name": "Inbox", "measures": [
        _m("created", "issues created, 7 days", "ghcache", collect="issues_created", trend=False),
        _m("duplicates", "issues closed as duplicate or wontfix, 7 days", "ghcache", collect="closed_dup", trend=False),
        _m("needs_info", "open issues waiting for needs-info", "ghcache", collect="needs_info_open", dir="low", trend=False)],
     "gaps": ["needs-triage to labelled time: no store of when a label was set"]},
    {"id": "executor", "name": "Executor", "measures": [
        _m("first_verify", "first-verify PASS share, 24 h", "stats", metric="Q1", dir="high"),
        _m("usage", "usage share of the day (%)", "usage_by_entity.json", collect="usage_share", unit="%", trend=False, entity="executor")],
     "gaps": ["tasks and time per task: the executor queue table is a local file of the PC, not read here",
              "usage per task", "corrections found by verify: needs a verify event line"]},
    {"id": "runner", "name": "Runner", "measures": [
        _m("starts", "run starts, 7 days", "stats.jsonl", collect="stat_events", names=["start"]),
        _m("stuck", "parked and blocked events, 7 days", "stats.jsonl", collect="stat_events", dir="low", names=["parked", "blocked"]),
        _m("lock", "pass.lock held (min)", "health", metric="C3")],
     "gaps": ["passes per hour and pass time: no pass log exists", "merge failures by cause: the trends reason keys are not stored as numbers"]},
    {"id": "watchdog", "name": "Watchdog", "measures": [
        _m("beat", "watchdog beat age (min)", "health", metric="I1"),
        _m("alarms", "alarms sent, 7 days", "alerts.json", collect="alerts_sent", dir="low", trend=False),
        _m("autofixes", "auto-fixes done, 7 days", "actions.log", collect="actions_done"),
        _m("restarts", "restarts by beatcheck, 7 days", "beatcheck.log", collect="beatcheck_restarts", dir="low"),
        _m("loop", "loop time: the last tick duration (s)", "tick.json", collect="tick_seconds", dir="low", unit="s", trend=False)],
     "gaps": ["auto-fixes failed: actions.log holds the successes only",
              "true vs false alarms: no green-again record per alarm"]},
    {"id": "governor", "name": "Governor", "measures": [
        _m("lanes", "lanes busy / allowed", "health", metric="C1", dir="high")],
     "gaps": ["forecast vs real usage: no stored forecast", "cuts and raises: the decision line history is not stored"]},
    {"id": "cloud", "name": "Cloud workers", "measures": [
        _m("time_to_pr", "start to PR, median 24 h (min)", "health", metric="F2"),
        _m("silent", "silent cloud run (min)", "health", metric="S1"),
        _m("review_rounds", "review fix rate, 24 h", "health", metric="F6"),
        _m("usage_per_pr", "usage per merged PR", "health", metric="C6")],
     "gaps": ["restarts (#1057): the restarts are not counted anywhere"]},
    {"id": "reviewers", "name": "Reviewers / testers", "measures": [
        _m("verdicts", "review verdicts (pass + fix), 7 days", "stats.jsonl", collect="stat_events", names=["review_pass", "review_fix"]),
        _m("fix_rate", "review fix rate, 24 h", "health", metric="F6"),
        _m("skips", "reviews skipped (same head / clean main merge), 7 days (#4444)", "stats.jsonl", collect="stat_events", names=["review_skip"], dir="low"),
        _m("main_red", "main red minutes", "health", metric="Q3"),
        _m("reverts", "reverts on main, 7 days", "health", metric="Q4")],
     "gaps": ["bugs that escaped to main after a review PASS (#4444): not measured, there is no link from a bug on main to the PR that merged just before it"]},
    {"id": "merge", "name": "Merge path / CI / canary / deploy", "measures": [
        _m("queue", "PR to merge, median 24 h (min)", "health", metric="F3"),
        _m("ci_time", "CI duration (min)", "health", metric="F7"),
        _m("ci_fail", "CI fail rate on PRs", "health", metric="Q2"),
        _m("flaky", "flaky commits, 7 days", "health", metric="Q6"),
        _m("canary", "canary failures among the last 3", "health", metric="Q7"),
        _m("deploy", "deploy state", "health", metric="Q8"),
        _m("owner_cards", "PRs merged after an owner card, 7 days (#2644)", "stats.jsonl", collect="merged_by", dir="low", owner=True),
        _m("auto_merged", "PRs merged without an owner card, 7 days (#2644)", "stats.jsonl", collect="merged_by", owner=False)], "gaps": []},
    {"id": "github", "name": "GitHub budget", "measures": [
        _m("calls", "GitHub calls per hour", "gh_rate.log", collect="gh_calls_per_hour", dir="low", unit="/h"),
        _m("critical", "minutes in critical, 24 h", "health", metric="C4")],
     "gaps": ["calls per component: only the total is scored (the per-reader split stays in gh_rate.log)"]},
    {"id": "pc", "name": "PC", "measures": [
        _m("load", "RAM / CPU of the PC (%)", "health", metric="I4")],
     "gaps": ["RAM and CPU per component: not measured"]},
]
BY_ID = {c["id"]: c for c in COMPONENTS}

# ---------- pure collectors over plain data: fn(data, lo, hi, **args) -> number | None ----------
def _t(line):
    """The local time a log line starts with (`YYYY-MM-DD HH:MM:SS`, written with time.strftime) -> epoch, or None."""
    try: return time.mktime(time.strptime(line[:19], "%Y-%m-%d %H:%M:%S"))
    except (ValueError, OverflowError): return None

def _lines(lines, lo, hi, pred=lambda l: True):
    return [l for l in lines or [] if (t := _t(l)) is not None and lo <= t < hi and pred(l)]

def handoff_saves(lines, lo, hi, role):
    if lines is None: return None
    return float(len(_lines(lines, lo, hi, lambda l: re.match(rf"\S+ \S+ save {re.escape(role)}:", l) is not None)))

def actions_done(lines, lo, hi):
    return None if lines is None else float(len(_lines(lines, lo, hi)))

def beatcheck_restarts(lines, lo, hi):
    return None if lines is None else float(len(_lines(lines, lo, hi, lambda l: "restarted it once" in l or "restart FAILED" in l)))

def merged_by(events, lo, hi, owner):
    """#2644: merged PRs (stats 'merged' events) cleared by an owner card (owner=True) or without one (auto / approver-first)."""
    if events is None: return None
    return float(sum(1 for e in events if e.get("event") == "merged" and lo <= e.get("ts", 0) < hi and (e.get("by") == "owner") == bool(owner)))

def events_count(rows, lo, hi, kind, role=None):
    if rows is None: return None
    return float(sum(1 for r in rows if r.get("kind") == kind and (role is None or r.get("role") == role) and lo <= r.get("ts", 0) < hi))

def stat_events(events, lo, hi, names):
    if events is None: return None
    return float(sum(1 for e in events if e.get("event") in names and lo <= e.get("ts", 0) < hi))

def alerts_sent(state, lo, hi):
    """Distinct rule+subject pairs whose LAST send is inside the window (alerts.json keeps only the last send per pair: a snapshot, no trend)."""
    if not isinstance(state, dict): return None
    return float(sum(1 for e in (state.get("items") or {}).values() if isinstance(e, dict) and lo <= e.get("last", 0) < hi))

def gh_calls_per_hour(lines, lo, hi):
    """gh_rate.log: `ts level pct who=... readers: a=3 b=4 [304: ...]` (one line per 5 min); the 304 group is free and not counted (#1102)."""
    if lines is None: return None
    calls, ts = 0, []
    for l in lines:
        try: t = float(l.split()[0])
        except (IndexError, ValueError): continue
        if not lo <= t < hi: continue
        ts.append(t)
        calls += sum(int(x.split("=")[1]) for x in l.partition("readers:")[2].partition("304:")[0].split() if "=" in x and x.split("=")[1].isdigit())
    if not ts: return None
    return round(calls / max(1.0, (max(ts) - min(ts)) / HOUR), 2)

def _issues(cache, state):
    return [i for i in (cache or {}).get(state) or [] if isinstance(i, dict)]

def issues_created(cache, lo, hi):
    if not isinstance(cache, dict) or "open" not in cache: return None
    return float(sum(1 for i in _issues(cache, "open") + _issues(cache, "closed") if lo <= H.iso(i.get("createdAt")) < hi))

def owner_report_issues(cache, lo, hi):
    if not isinstance(cache, dict) or "open" not in cache: return None
    return float(sum(1 for i in _issues(cache, "open") + _issues(cache, "closed") if "owner report" in str(i.get("title", "")).lower() and lo <= H.iso(i.get("createdAt")) < hi))

def closed_dup(cache, lo, hi):
    if not isinstance(cache, dict) or "closed" not in cache: return None
    return float(sum(1 for i in _issues(cache, "closed") if H.labels(i) & {"duplicate", "wontfix"} and lo <= H.iso(i.get("closedAt")) < hi))

def needs_info_open(cache, lo, hi):
    if not isinstance(cache, dict) or "open" not in cache: return None
    return float(sum(1 for i in _issues(cache, "open") if "needs-info" in H.labels(i)))

def usage_share(table, lo, hi, entity):
    """usage_by_entity.json rows {entity, day_pct}: the day's share of one entity (a snapshot of the last 24 h)."""
    if not isinstance(table, dict) or not table.get("rows"): return None
    return round(sum(float(r.get("day_pct") or 0) for r in table["rows"] if str(r.get("entity", "")).split("/")[0] == entity), 2)

def tick_seconds(data, lo, hi):
    """tick.json {ts, s} written by watchdog.tick(): the duration of the last pass, when it ended inside the window (a stale file = grey)."""
    if not isinstance(data, dict) or not isinstance(data.get("s"), (int, float)) or not lo <= data.get("ts", 0) < hi: return None
    return round(float(data["s"]), 1)

COLLECT = {f.__name__: f for f in (handoff_saves, actions_done, beatcheck_restarts, events_count, stat_events, alerts_sent, gh_calls_per_hour,
                                   issues_created, owner_report_issues, closed_dup, needs_info_open, usage_share, tick_seconds, merged_by)}
SOURCE = {"handoff.log": "handoff", "events.jsonl": "events", "alerts.json": "alerts", "actions.log": "actions", "beatcheck.log": "beatcheck",
          "gh_rate.log": "gh_rate", "usage_by_entity.json": "usage", "ghcache": "cache", "stats.jsonl": "stats", "tick.json": "tick"}   # measure source -> key of `extra`

# ---------- reading the live files (each part isolated; a missing file = None = grey) ----------
def load_extra(runs=None):
    runs = Path(runs or RUNS)
    def lines(p):
        try: return Path(p).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError: return None
    def js(p):
        try: return json.loads(Path(p).read_text(encoding="utf-8"))
        except (OSError, ValueError): return None
    ev = H.read_rows(runs / "health" / "events.jsonl") if (runs / "health" / "events.jsonl").exists() else None
    st = H.read_rows(runs / "stats.jsonl") if (runs / "stats.jsonl").exists() else None
    return {"handoff": lines(runs / "handoff.log"), "events": ev, "alerts": js(runs / "alerts.json"), "actions": lines(runs / "health" / "actions.log"),
            "beatcheck": lines(runs / "beatcheck.log"), "gh_rate": lines(runs / "gh_rate.log"), "usage": js(runs / "usage_by_entity.json"),
            "cache": js(runs / "gh_cache.json"), "stats": st, "tick": js(runs / "health" / "tick.json")}

# ---------- the score ----------
def _floor(unit): return FLOOR.get(unit, COUNT_FLOOR)      # a plain count has unit "count"

def _moved(now_v, base, d, unit):
    """'up' (better) / 'down' (worse) / 'same' by more than max(25 % of the baseline, the floor); None when not judged."""
    if now_v is None or base is None or d not in ("low", "high"): return None
    if abs(now_v - base) <= max(REL * abs(base), _floor(unit)): return "same"
    worse = now_v > base if d == "low" else now_v < base
    return "down" if worse else "up"

def _baseline(rows, id, now, days=7):
    xs = [r["p50"] for r in rows or [] if r.get("id") == id and now - days * DAY <= r.get("hour", 0) < now and isinstance(r.get("p50"), (int, float))]
    return statistics.median(xs) if len(xs) >= 3 else None

def measure(m, ms, rows, now, extra):
    """One measure -> {v, c, arrow}. A failing collector is grey, never an error."""
    try:
        if m["metric"]:
            spec = H.SPECS.get(m["metric"]) or {}
            cur = (ms or {}).get(m["metric"]) or {}
            v, c = cur.get("v"), cur.get("c") if cur.get("c") in RANK else "n"
            d = m["dir"] or spec.get("dir")
            return {"v": v, "c": c, "arrow": _moved(v, _baseline(rows, m["metric"], now), d, spec.get("unit", "")) if c != "n" or v is not None else None}
        fn, data = COLLECT[m["collect"]], (extra or {}).get(SOURCE[m["source"]])
        v = fn(data, now - 7 * DAY, now + 1, **m["args"])
        arrow = None
        if m["trend"] and m["dir"] and v is not None:
            arrow = _moved(v, fn(data, now - 14 * DAY, now - 7 * DAY, **m["args"]), m["dir"], m["unit"])
        return {"v": v, "c": "n", "arrow": arrow}      # no threshold of its own today: grey, arrow only
    except Exception:
        return {"v": None, "c": "n", "arrow": None}

def score(ms, rows, now, extra=None):
    """-> {component_id: {"c": g|y|r|n, "arrow": up|down|same|None, "worst": measure key | None}}.
    ms = state.json `metrics`; rows = rollup.jsonl rows; extra = load_extra() data (a missing source = grey measures)."""
    out = {}
    for comp in COMPONENTS:
        res = [(m["key"], measure(m, ms, rows, now, extra)) for m in comp["measures"]]
        c = H.overall([r["c"] for _, r in res])
        worst = None
        if c != "n":
            worst = max(res, key=lambda kr: (RANK.get(kr[1]["c"], 0), kr[1]["arrow"] == "down"))[0]
        arrows = [r["arrow"] for _, r in res if r["arrow"]]
        arrow = "down" if "down" in arrows else "up" if "up" in arrows else "same" if arrows else None
        out[comp["id"]] = {"c": c, "arrow": arrow, "worst": worst}
    return out

def details(ms, rows, now, extra=None):
    """{component_id: {measure_key: {v, c, arrow}}}: what --text and a card show under each component."""
    return {comp["id"]: {m["key"]: measure(m, ms, rows, now, extra) for m in comp["measures"]} for comp in COMPONENTS}

# ---------- the weekly line ----------
def _delta(a, b):
    """-1 worse, +1 better, 0 same of component state a (now) against b (last week; may be missing)."""
    ra, rb = RANK.get((a or {}).get("c"), 0), RANK.get((b or {}).get("c"), 0)
    if ra and rb and ra != rb: return -1 if ra > rb else 1
    return -1 if (a or {}).get("arrow") == "down" else 1 if (a or {}).get("arrow") == "up" else 0

def weekly_line(sc_now, sc_prev):
    """ONE Hebrew paragraph. Worse = a worse colour than last week, or the same colour and the arrow down; better likewise. sc_prev may be empty."""
    names = {c["id"]: c["name"] for c in COMPONENTS}
    worse, better = [], []
    for id, a in (sc_now or {}).items():
        d = _delta(a, (sc_prev or {}).get(id))
        (worse if d < 0 else better if d > 0 else []).append(names.get(id, id))
    if worse and better: return f"רכיבים שהידרדרו: {', '.join(worse)}; השתפרו: {', '.join(better)}."
    if worse: return f"רכיבים שהידרדרו: {', '.join(worse)}."
    if better: return f"רכיבים שהשתפרו: {', '.join(better)}."
    return "רכיבי המערכת: ללא שינוי מהשבוע שעבר."

def il_day(t): return IT.now_il(t).strftime("%Y-%m-%d")

def weekly_due(now, st):
    """Sunday, from 08:00 Israel time, once per Israel date (st['weekly_day'], set by weekly())."""
    n = IT.now_il(now)
    return n.weekday() == 6 and n.hour >= 8 and st.get("weekly_day") != il_day(now)

def weekly(now, st, ms, rows, extra=None):
    """The entry the health job calls after the daily line: when due, score now, build the line against the scorecard recorded last Sunday
    (st['week_score']), record this one in `st` and the date. -> the line, or None (not due)."""
    if not weekly_due(now, st): return None
    sc = score(ms, rows, now, extra)
    line = weekly_line(sc, st.get("week_score"))
    st["week_score"], st["weekly_day"] = sc, il_day(now)
    return line

# ---------- the ONE role event line ----------
def event(kind, role, now=None, runs=None):
    """Append {ts, kind, role} to .runs/health/events.jsonl (kind: tell | answer; never the text of the note, no play data); kept 30 days.
    Never raises: a note must never fail because the counting did."""
    try:
        now = int(time.time() if now is None else now)
        p = H.hdir(runs or RUNS) / "events.jsonl"
        old = H.read_rows(p) if p.exists() else []
        if any(r.get("ts", 0) < now - EVENTS_KEEP_S for r in old):
            H._write_rows(p, [r for r in old if r.get("ts", 0) >= now - EVENTS_KEEP_S])
        with open(p, "a", encoding="utf-8", newline="\n") as f: f.write(json.dumps({"ts": now, "kind": str(kind), "role": str(role)}) + "\n")
        return True
    except Exception:
        return False

# ---------- the watchdog loop time ----------
def write_tick(seconds, now=None, runs=None, steps=()):
    """ONE number: .runs/health/tick.json {ts, s} = how long the last watchdog.tick() took (overwritten each pass). Never raises."""
    try:
        now = int(time.time() if now is None else now)
        p = H.hdir(runs or RUNS) / "tick.json"
        AW.write_text(p, json.dumps({"ts": now, "s": round(float(seconds), 2), **({"steps": {str(n): float(v) for n, v in steps}} if steps else {})}))
        return True
    except Exception:
        return False

# ---------- text ----------
ARROW = {"up": "up", "down": "down", "same": "same", None: "-"}

def text(runs=None, now=None):
    now = int(time.time() if now is None else now); runs = Path(runs or RUNS)
    d = H.hdir(runs)
    ms = H.load_state(d).get("metrics") or {}
    rows, extra = H.read_rows(d / "rollup.jsonl"), load_extra(runs)
    sc, det = score(ms, rows, now, extra), details(ms, rows, now, extra)
    names = {"g": "green", "y": "yellow", "r": "red", "n": "grey"}
    lines = [f"scorecard: {names[H.overall([s['c'] for s in sc.values()])]} ({sum(1 for s in sc.values() if s['c'] == 'g')} of {len(sc)} components green)"]
    for comp in COMPONENTS:
        s = sc[comp["id"]]
        lines.append(f"{comp['name']:34} [{s['c']}] {ARROW[s['arrow']]:4}" + (f" worst: {s['worst']}" if s["c"] in ("y", "r") else "") + (f"  gaps: {len(comp['gaps'])}" if comp["gaps"] else ""))
    return "\n".join(lines)

if __name__ == "__main__":
    if sys.argv[1:] == ["--text"]: print(text())
    else: print(__doc__.splitlines()[-1]); sys.exit(2)
