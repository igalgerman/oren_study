"""#2474: median and p90 per stage from intake to live, for the nightly report (stats.jsonl stage events + issue created times).
Stages: queued (created -> start), running (start -> worker_done), review (worker_done -> first review_pass),
fix (review_fix -> fix_done, summed), merge OK (last review_pass -> merged), deploy (merged -> deployed). Pure, read-only."""
STAGES = ("queued", "running", "review", "fix", "merge OK", "deploy")

def median(xs):
    xs = sorted(xs); n = len(xs)
    return None if not n else xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2

def p90(xs):
    xs = sorted(xs)
    return None if not xs else xs[min(len(xs) - 1, -(-9 * len(xs) // 10) - 1)]

def durations(events, created=None):
    """{issue: {stage: seconds}} for every issue whose latest run reached `deployed`; missing stages are left out."""
    created = created or {}
    per = {}
    for e in sorted((e for e in events if isinstance(e, dict) and "issue" in e and "ts" in e), key=lambda e: e["ts"]):
        n, ev, ts = e["issue"], e.get("event"), e["ts"]
        if ev == "start": per[n] = {"start": ts}; continue
        p = per.get(n)
        if p is None: continue
        if ev == "worker_done": p.setdefault("wd", ts)
        elif ev == "review_pass":
            p.setdefault("rp1", ts); p["rp"] = ts
        elif ev == "review_fix": p["fx0"] = ts
        elif ev == "fix_done" and "fx0" in p: p["fix"] = p.get("fix", 0) + ts - p.pop("fx0")
        elif ev == "merged": p["merged"] = ts
        elif ev == "deployed" and "merged" in p and "live" not in p: p["live"] = ts
    out = {}
    for n, p in per.items():
        if "live" not in p: continue
        d = {}
        c = created.get(n)
        if c is not None and c <= p["start"]: d["queued"] = p["start"] - c
        if "wd" in p: d["running"] = p["wd"] - p["start"]
        if "wd" in p and "rp1" in p: d["review"] = p["rp1"] - p["wd"]
        if "fix" in p: d["fix"] = p["fix"]
        if "rp" in p: d["merge OK"] = p["merged"] - p["rp"]
        d["deploy"] = p["live"] - p["merged"]
        d["_live"] = p["live"]; d["_total"] = p["live"] - (c if c is not None and c <= p["start"] else p["start"])
        out[n] = d
    return out

def _cell(xs):
    return "-" if not xs else f"{round(median(xs) / 60)}/{round(p90(xs) / 60)}"

def line(events, created, now):
    """The one STAGE-TIMES line: median/p90 minutes per stage for issues live in the last 24 h and the last 7 days."""
    rows = [d for d in durations(events, created).values() if d["_live"] > now - 7 * 86400]
    if not rows: return "STAGE-TIMES: none: no issue went live in 7 days"
    day = [d for d in rows if d["_live"] > now - 86400]
    parts = []
    for s in STAGES:
        parts.append(f"{s} {_cell([d[s] for d in day if s in d])} | {_cell([d[s] for d in rows if s in d])}")
    parts.append(f"to live {_cell([d['_total'] for d in day])} | {_cell([d['_total'] for d in rows])}")
    return "STAGE-TIMES (min, median/p90, 24 h | 7 d): " + "; ".join(parts)

def created_times(cache):
    """{issue: epoch created} from the gh cache ({open: [...], closed: [...]}, createdAt ISO)."""
    import calendar, time
    out = {}
    for i in (cache.get("open") or []) + (cache.get("closed") or []):
        try: out[i["number"]] = calendar.timegm(time.strptime(i["createdAt"][:19], "%Y-%m-%dT%H:%M:%S"))
        except (KeyError, TypeError, ValueError): pass
    return out
