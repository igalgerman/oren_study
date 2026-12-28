"""#4339 (factory 10x step 4): the review effort rule. Opus medium is the default review; Opus high only for Tier R files (and the Tier R issue labels), approver.REVIEW_HIGH (runner.py, config.toml),
the core label, money and security (labels, or a money / secret word in a changed file name: approver.keep_word_path); never below medium. Opus high costs about 2.9 times medium and sends back about the same share.
  - pick(): (effort, why) of one review. The ONE place in config: tools/runner/config.toml [review_effort] (tiered, high_labels). tiered = false, or the
    quality guard file, = the previous rule (runner.floors with the issue's effort: effort:high -> high, an asked higher effort kept).
  - measure(): weighted M per review and fix-verdict rate (review_log.jsonl), escapes (stats.jsonl, causes.escapes) for a window.
  - guard(): the quality guard. Over 50 reviews after the switch against the 50 before it: the fix-verdict rate fell by more than 5 points, or the escape rate
    (50 merges each side, 24 h old) rose = revert: the guard file switches the previous rule back on.
CLI: `python3 tools/runner/review_effort.py measure [--days 3] [--runs DIR]` | `guard [--runs DIR]` (unknown flags: exit 2). Test: test_review_effort.py."""
import json, os, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
GUARD_FILE = "review_effort_guard.json"
GUARD_REVIEWS = 50
GUARD_POINTS = 5.0
HIGH_LABELS = ("core", "money", "security")
TIER_R_LABELS = ("no-automerge", "owner-merge")
MODEL_KINDS = ("review", "rereview")

def _runs(runs=None):
    return Path(runs or os.environ.get("RUNNER_RUNS") or HERE / ".runs")

# ---------- the guard file
def read_guard(runs=None):
    try: return json.loads((_runs(runs) / GUARD_FILE).read_text(encoding="utf-8")) or {}
    except (OSError, ValueError): return {}

def write_guard(runs=None, off=False, why="", since=None):
    g = read_guard(runs)
    g.update({"off": bool(off), "why": why, "ts": int(time.time())})
    if since is not None: g["since"] = int(since)
    p = _runs(runs) / GUARD_FILE; p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(g), encoding="utf-8")
    return g

def mark_since(runs=None, now=None):
    """The switch time (the first review under the rule): the line between 'before' and 'after'. Written once. Never raises."""
    try:
        if "since" not in read_guard(runs): write_guard(runs, off=False, why="first review under the #4339 rule", since=int(now or time.time()))
    except Exception: pass

# ---------- the rule
def _table(cfg):
    t = (cfg or {}).get("review_effort")
    return t if isinstance(t, dict) else {}

def _previous(labels, effort, note):
    import runner
    return runner.floors("reviewer", None, effort, labels)[1], f"previous rule ({note}): the issue's effort, at least medium"

def pick(labels, files, cfg=None, runs=None, effort=None):
    """-> (effort, why) for one Opus review. labels = the issue / PR labels, files = the changed paths, effort = the issue's effort (previous rule only)."""
    labels, files, t = list(labels or ()), list(files or ()), _table(cfg)
    if not t.get("tiered", True): return _previous(labels, effort, "review_effort.tiered = false")
    g = read_guard(runs)
    if g.get("off"): return _previous(labels, effort, f"quality guard: {g.get('why') or 'off'}")
    if tr := [l for l in labels if l in TIER_R_LABELS]: return "high", f"Tier R label {tr[0]}"
    try:
        import runner
        if tf := [f for f in files if runner.tier_r_path(f)]: return "high", f"Tier R file {tf[0]}"
    except Exception: pass
    try:
        import approver
        if hf := [f for f in files if f in approver.REVIEW_HIGH]: return "high", f"factory file {hf[0]}"      # #5713: runner.py, config.toml
        # money and security by file name (secret, token, credit_, billing ...): no money/security label exists
        if kf := [f for f in files if approver.keep_word_path(f)]: return "high", f"money or security file {kf[0]}"
    except Exception: pass
    high = t.get("high_labels", HIGH_LABELS)
    if hl := [l for l in labels if l in high]: return "high", f"label {hl[0]}"
    return "medium", "default (#4339: no Tier R file, no money / security file, no core / money / security label)"

# ---------- measure and guard
def _wm(r):
    try:
        import usage_entities as U
        w, cw = U.weight(r.get("model")), U.CACHE_READ_W
    except Exception: w, cw = 1.0, 0.1
    t = r.get("tokens") if isinstance(r.get("tokens"), dict) else {}
    n = lambda k: t.get(k) if isinstance(t.get(k), (int, float)) else 0
    return (n("input") + n("output") + cw * n("cache_read")) * w / 1e6

def _model_reviews(rows):
    return sorted((r for r in rows if isinstance(r, dict) and r.get("kind") in MODEL_KINDS and r.get("verdict")), key=lambda r: r.get("ts", 0))

def _fix_rate(rs):
    return 100 * sum(r.get("verdict") == "fix" for r in rs) / len(rs) if rs else 0.0

def measure(rows, events, since, until):
    """rows = review_log rows, events = stats events. -> {reviews, weighted_m_per_review (over the rows with a TOKENS line), fix_rate, escapes, by_effort}."""
    import causes
    rs = [r for r in _model_reviews(rows) if since <= r.get("ts", 0) < until]
    known = [r for r in rs if isinstance(r.get("tokens"), dict)]
    by = {}
    for r in rs: by[r.get("effort") or "?"] = by.get(r.get("effort") or "?", 0) + 1
    return {"reviews": len(rs), "weighted_m_per_review": (sum(_wm(r) for r in known) / len(known)) if known else 0.0, "measured": len(known),
            "fix_rate": _fix_rate(rs), "escapes": causes.escapes(events, since, until), "by_effort": by}

def measure_line(m, label=""):
    esc = m["escapes"]
    e = f"escapes {esc['count']} of {esc['total']} merges" + (f" ({esc['rate']}%)" if esc.get("rate") is not None else "")
    return (f"REVIEW-EFFORT{(' ' + label) if label else ''}: {m['reviews']} reviews ({', '.join(f'{k} {v}' for k, v in sorted(m['by_effort'].items())) or 'none'}), "
            f"weighted {m['weighted_m_per_review']:.2f} M per review ({m['measured']} measured), fix verdicts {m['fix_rate']:.0f} percent, {e} (#4339)")

def _esc_rate(events, merges):
    import causes
    if not merges: return None
    ev = [e for e in events if isinstance(e, dict) and e.get("event") != "merged"] + list(merges)      # only these merges are counted
    return causes.escapes(ev, 0, float("inf"))["rate"]

def guard(rows, events, since, reviews=GUARD_REVIEWS, points=GUARD_POINTS, now=None):
    """-> {decision: wait|keep|revert, before, after, why}: the last `reviews` model reviews before `since` against the first `reviews` after it (fix-verdict
    rate), and the last / first `reviews` merges (24 h old) for the escape rate. Only the fix rate decides wait; too few merges skip the escape check."""
    now = time.time() if now is None else now
    rs = _model_reviews(rows)
    b, a = [r for r in rs if r.get("ts", 0) < since][-reviews:], [r for r in rs if r.get("ts", 0) >= since][:reviews]
    fb, fa = _fix_rate(b), _fix_rate(a)
    out = {"before": fb, "after": fa, "why": ""}
    if len(a) < reviews or len(b) < reviews: return {**out, "decision": "wait"}
    if fb - fa > points: return {**out, "decision": "revert", "why": f"fix-verdict rate fell from {fb:.0f} to {fa:.0f} percent over {reviews} reviews (#4339)"}
    ms = sorted((e for e in events if isinstance(e, dict) and e.get("event") == "merged" and "issue" in e), key=lambda e: e.get("ts", 0))
    mb = [e for e in ms if e.get("ts", 0) < since][-reviews:]
    ma = [e for e in ms if since <= e.get("ts", 0) <= now - 86400][:reviews]
    if len(mb) >= reviews and len(ma) >= reviews:
        eb, ea = _esc_rate(events, mb), _esc_rate(events, ma)
        if ea > eb: return {**out, "decision": "revert", "why": f"escape rate rose from {eb:.0f} to {ea:.0f} percent over {reviews} merges (#4339)"}
    return {**out, "decision": "keep"}

def check_guard(runs=None):
    """Read review_log.jsonl and stats.jsonl, run guard(); a revert writes the guard file (the previous rule returns). -> the guard result or None. Never raises."""
    try:
        g = read_guard(runs)
        if g.get("off") or "since" not in g: return None
        import review_log, stats
        res = guard(review_log.rows(_runs(runs)), stats.read_events(_runs(runs) / "stats.jsonl"), g["since"])
        if res["decision"] == "revert": write_guard(runs, off=True, why=res["why"])
        return res
    except Exception: return None

def main(argv):
    args = list(argv)
    if not args or args[0] not in ("measure", "guard"): print(__doc__.splitlines()[-1]); return 2
    cmd, rest, opts = args[0], args[1:], {"--days": "3", "--runs": None}
    while rest:
        k = rest.pop(0)
        if k not in opts or not rest: print(f"unknown or incomplete flag: {k}"); return 2
        opts[k] = rest.pop(0)
    runs = opts["--runs"]
    if cmd == "guard":
        res = check_guard(runs); print(f"REVIEW-EFFORT guard: {res['decision'] if res else 'not started or already off'}" + (f" (fix verdicts before {res['before']:.0f}, after {res['after']:.0f} percent)" if res else "")); return 0
    import review_log, stats
    rows, ev, days, since = review_log.rows(_runs(runs)), stats.read_events(_runs(runs) / "stats.jsonl"), float(opts["--days"]) * 86400, read_guard(runs).get("since")
    if since: print(measure_line(measure(rows, ev, since - days, since), "before")); print(measure_line(measure(rows, ev, since, since + days), "after"))
    else: now = time.time(); print(measure_line(measure(rows, ev, now - days, now), "last days"))
    return 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
