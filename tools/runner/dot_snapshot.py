#!/usr/bin/env python3
"""#2276 the dot's `snapshot` op (epic 2188): ONE neutral text of the factory state, read ONLY from local cached files in .runs/ (RUNNER_RUNS):
board.json (lanes, idle cause, ready count, per-PR blocker), usage.json (5 h + week meter), main_ci.json, health/card.json. Never gh, never a network call, writes nothing.
Each part says its age_s; a part older than its limit says "stale (age)" and still answers; a missing part says "no data", never a guess.
Free text from the files (idle cause) passes a scrub: a dollar, key, token or secret word -> 'withheld'. Pure code, no AI.
  python3 tools/runner/dot_reads.py snapshot
  write_pass(runs, ready, started, why): the runner pass calls it; board.py copies .runs/pass.json into board.json (`pass`)."""
import atomic_io as AW
import json, os, re, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
LIMITS = {"board": 300, "ready": 600, "usage": 1800, "ci": 1800, "card": 86400, "runs": 90000}     # seconds: older = "stale"
BLOCKER = {"owner": "owner merge-OK", "draft": "draft", "blocked": "parked (blocked)", "conflict": "merge conflict", "ci-red": "CI red",
           "ci": "CI running", "merging": "auto-merging", "review": "waits for review"}
RISKY = re.compile(r"(?i)(\$|\bsk-|token|api[ _-]?key|secret|password|credential|@\w)")

def runs_dir(): return Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")

def _read(name):
    p = runs_dir() / name
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return (d if isinstance(d, dict) else None), p.stat().st_mtime
    except Exception: return None, None

def _num(x): return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None

def _text(s, n=80):
    s = " ".join(str(s or "").split())
    return "withheld" if RISKY.search(s) else s[:n]

def nameref(n, title, max=40):
    """#2413: name first, number after; a missing title says so, never a bare number."""
    return f"{_text(title, max) or 'name not cached'} (#{n})"

def _part(d, mtime, now, limit, keys=("at", "ts")):
    """-> (age_s, stale-flag) from the file's own time field, else its modified time."""
    at = next((_num(d.get(k)) for k in keys if _num(d.get(k))), None) if d else None
    at = mtime if at is None else at
    age = max(0, int(now - at)) if at is not None else None
    return age, age is not None and age > limit

def _age(age, stale): return f"stale (age_s={age})" if stale else f"age_s={age}"

def _bucket(u, kind, old):
    for b in u.get("buckets") or []:
        if isinstance(b, dict) and b.get("kind") == kind and _num(b.get("pct")) is not None: return b["pct"]
    return _num(u.get(old))

def _runs_usage(now, top=5):
    """#2305 usage per run (issue + role, share of the week) from .runs/usage_by_entity.json (the daily table usage_entities writes): local file only, no dollars, no text."""
    d, m = _read("usage_by_entity.json")
    if d is None: return "usage per run: no data"
    age, st = _part(d, m, now, LIMITS["runs"])
    rows = [r for r in d.get("rows") or [] if isinstance(r, dict) and isinstance(r.get("issue"), int) and _num(r.get("week_pct")) and r["week_pct"] > 0]
    rows.sort(key=lambda r: -r["week_pct"])
    if st: return f"usage per run: stale ({age}s old)"
    if not rows: return f"usage per run: none recorded ({_age(age, st)})"
    return "usage per run: " + "; ".join(f"{_text(r.get('entity'), 40)} {r['week_pct']:.1f}% of week" for r in rows[:top]) + f" ({_age(age, st)})"

def snapshot(now=None):
    now = time.time() if now is None else now
    out = [f"snapshot observed_at={time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now))} (cached files only)"]
    b, bm = _read("board.json")
    if b is None: out += ["lanes: no data", "ready: no data", "PRs: no data"]
    else:
        age, st = _part(b, bm, now, LIMITS["board"]); a = _age(age, st)
        pl, ps = b.get("plan") or {}, b.get("pass") or {}
        lanes = b.get("lanes") or {}; busy = len(lanes.get("issues") or []) if isinstance(lanes, dict) and lanes.get("issues") is not None else _num(pl.get("busy"))
        allowed = _num(pl.get("allowed"))
        if busy is None: out.append(f"lanes: no data ({a})")
        else:
            idle = max(0, int(allowed) - int(busy)) if allowed is not None else 0
            cause = _text(ps.get("idle_cause") or pl.get("reason")) if idle else ""
            out.append(f"lanes: busy {int(busy)}, idle {idle}" + (f"; cause: {cause}" if cause else "") + f" ({a})")
        if _num(ps.get("ready")) is None: out.append(f"ready: no data ({a})")
        else:
            ra, rs = _part(ps, None, now, LIMITS["ready"])      # #2279 an old count is never shown
            out.append(f"ready: ready queue stale (age {ra}s), count withheld" if rs else f"ready: {int(ps['ready'])} (age_s={ra})")
        prs = [p for p in b.get("prs") or [] if isinstance(p, dict) and isinstance(p.get("n"), int)]
        out.append("PRs: " + ("; ".join(f"{nameref(p['n'], p.get('title'))} {BLOCKER.get(p.get('why'), 'waits')}" for p in prs[:8]) if prs else "none open") + f" ({a})")
    c, cm = _read("main_ci.json")
    if c is None: out.append("main CI: no data")
    else:
        age, st = _part(c, cm, now, LIMITS["ci"]); s = str(c.get("state") or "")
        w = "pass" if s == "SUCCESS" else "fail" if s in ("FAILURE", "ERROR") else "running" if s else "no data"
        out.append(f"main CI: {w} ({_age(age, st)})" if not st else f"main CI: stale ({age}s old), last {w} (age_s={age})")
    u, um = _read("usage.json")
    if u is None: out.append("meters: no data")
    else:
        age, st = _part(u, um, now, LIMITS["usage"]); f, w = _bucket(u, "five_hour", "five_h_pct"), _bucket(u, "seven_day", "week_pct")
        show = lambda v: "no data" if v is None else f"{v:.0f}%"
        no5h = f is None and w is not None and isinstance(u.get("buckets"), list)      # #2395: a week-only plan has no 5h limit: not 'no data', no alarm
        out.append(f"meters: week {show(w)}, 5h {'no 5h limit on this plan' if no5h else show(f)} ({_age(age, st)})")
    out.append(_runs_usage(now))
    k, km = _read("health/card.json")
    if k is None: out.append("health card: no data")
    else:
        age, st = _part(k, km, now, LIMITS["card"]); out.append(f"health card: {_text(k.get('word') or k.get('status') or 'present', 40)} ({_age(age, st)})")
    return "\n".join(out)

def write_pass(runs, ready, started, why, now=None, code="", issues=(), picked=None, dropped=None, free=None, step="", refused=None):
    """the runner pass: ready count + why nothing started -> .runs/pass.json (board.py puts it in board.json). #2747: + the reason code and the issues it names. Never raises.
    #5486: a pass that started work but left `free` lanes keeps code / issues / step (idle_cause stays empty: it did start).
    #5056: refused = {issue: rule} when every pick was refused; refused_since = the first pass of that unbroken run (kept from the last pass.json), else None."""
    try:
        p = Path(runs) / "pass.json"
        now = time.time() if now is None else now
        since = None
        if refused and not started:
            try: old = json.loads(p.read_text(encoding="utf-8")).get("refused_since")
            except (OSError, ValueError, AttributeError): old = None
            since = old if isinstance(old, (int, float)) and old <= now else int(now)
        AW.write_text(p, json.dumps({"at": int(time.time() if now is None else now), "ready": int(ready), "idle_cause": "" if started else _text(why, 120),
                                  "code": "" if started and not free else _text(code, 20), "issues": [] if started and not free else [int(n) for n in list(issues)[:20]],
                                  "picked": [int(n) for n in picked or []], "dropped": {str(n): _text(w, 80) for n, w in (dropped or {}).items()}, "free": free, "step": "" if started and not free else _text(step, 200),
                                  "refused": {str(n): _text(w, 120) for n, w in (refused or {}).items()} if since else {}, "refused_since": since}))     # #3643: what the pass picked, dropped (reason), free slots; #4098: the named step that emptied the picks, for the alarms)
    except Exception: pass

def note_refused(runs, refused, ready=0, step="", now=None):
    """#5056: the watchdog's lane check refused every pick, so no pass starts and none writes pass.json: record {issue: rule} there (same refused_since clock).
    `at` stays the last real pass (the 'no runner pass' alarms read it); refused_at is this check's time. refused empty = the episode ended. Never raises."""
    try:
        p = Path(runs) / "pass.json"
        now = time.time() if now is None else now
        try: d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError): d = None
        if not isinstance(d, dict):
            if refused: write_pass(runs, ready, 0, step, now=now, code="NO-START", issues=refused, step=step, refused=refused)
            return
        if not refused and not d.get("refused_since"): return
        old = d.get("refused_since")
        d["refused_since"] = (old if isinstance(old, (int, float)) and old <= now else int(now)) if refused else None
        d["refused"], d["refused_at"] = {str(n): _text(w, 120) for n, w in (refused or {}).items()}, int(now)
        AW.write_text(p, json.dumps(d))
    except Exception: pass

if __name__ == "__main__": print(snapshot())
