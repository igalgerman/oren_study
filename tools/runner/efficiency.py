"""#2054: the daily EFFICIENCY line of the night report, from .runs/stats.jsonl events (no model, read-only):
tokens per merged issue (input+output+cache_read of all its runs, #2051), batch vs single; reviews the pre-check bounced (event precheck_fix, #1755);
rounds per merge (review FIX rounds + 1), split by the model of the issue's FIRST review (Sonnet-first vs Opus-first).
Points: the week meter's rise over the window / merged issues (not recorded per issue, so not split batch vs single)."""
import usage_monitor
TOK = ("input", "output", "cache_read")

def _tokens(events):
    per = {}
    for e in events:
        if e.get("role") and all(isinstance(e.get(k), int) for k in TOK):
            per[e["issue"]] = per.get(e["issue"], 0) + sum(e[k] for k in TOK)
    return per

def line(events, since=0, hist=None, now=None):
    """Pure: stats events -> the one EFFICIENCY line for events with ts >= since. hist = usage_hist.jsonl rows ({at, week}) and now give the
    week-meter points the window cost (usage_monitor.week_burn), shown per merged issue ("points no data" without 2 samples; not split batch/single)."""
    ev = [e for e in events if isinstance(e, dict) and e.get("ts", 0) >= since and "issue" in e]
    merged = sorted({e["issue"] for e in ev if e.get("event") == "merged"})
    bounced = sum(1 for e in ev if e.get("event") == "precheck_fix")
    if not merged: return f"EFFICIENCY: none: no merged issues in 24 h; precheck bounced {bounced} reviews"
    burn = usage_monitor.week_burn(hist or [], now, now - since) if now is not None else None
    points = f"{burn / len(merged):.1f} points per merged issue" if burn is not None else "points no data"
    allev = [e for e in events if isinstance(e, dict) and "issue" in e]      # an issue merged today may have started (and spent tokens) before the window
    batch = {e["issue"] for e in allev if e.get("event") == "start" and e.get("batch")}
    per = {n: t for n, t in _tokens(allev).items() if t > 0}
    def tok(label, group):
        got = [per[n] for n in group if n in per]
        return f"{label} {sum(got) / len(got) / 1000:.0f}k tokens per merged issue ({len(got)})" if got else f"{label} no data"
    reviews = sorted((e for e in allev if e.get("event") in ("review_pass", "review_fix") and e.get("review_model")), key=lambda e: e["ts"])
    first, fixes = {}, {}
    for e in reviews:
        first.setdefault(e["issue"], e["review_model"])
        if e["event"] == "review_fix": fixes[e["issue"]] = fixes.get(e["issue"], 0) + 1
    def rounds(model):
        g = [n for n in merged if first.get(n) == model]
        return f"{model}-first {sum(fixes.get(n, 0) + 1 for n in g) / len(g):.1f} ({len(g)})" if g else f"{model}-first no data"
    return (f"EFFICIENCY: {points}; {tok('batch', [n for n in merged if n in batch])}, {tok('single', [n for n in merged if n not in batch])}; "
            f"precheck bounced {bounced} reviews; rounds per merge {rounds('sonnet')}, {rounds('opus')}")
