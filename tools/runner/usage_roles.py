"""#2396: tokens per role and model per day for 7 days, plus cache reads and the cache-hit share per role.

Numbers only: no dollars, no prompt text, no play data. Saved in .runs/usage_roles.json as {"days": {"YYYY-MM-DD": {role: {model: {...}}}}}
(the watchdog's usage tick rewrites today's entry from today's rows only (#4965: the rows it reads span the last 24 h, so without of_day a window of yesterday
was counted again in today's row); older days stay, days older than KEEP_DAYS go).
Cache-hit share of a role = cache reads / (fresh input + cache writes + cache reads): how much of what it sent was served from the cache.
"""
import json, os, re, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
NAME = "usage_roles.json"
KEEP_DAYS = 7

def role_of(entity):
    """'#12 worker' -> worker, 'inspector/sub:x' -> inspector, '#5 merged' -> merged (the same rule as governor.burn_by_role)."""
    e = re.sub(r"^#\d+\s+", "", str(entity or "")).split("/")[0].strip()
    return "approver" if re.match(r"^PR\d+ approver$", e) else e or "other"      # #4829: approver estimate rows are one role

def by_role(rows):
    """Pure: usage rows (entity, model, tokens, cache_read, prompt) -> {role: {model: {tokens, cache_read, prompt}}}. Proxy rows (cloud run-minutes) carry no tokens and are skipped."""
    out = {}
    for r in rows or []:
        if r.get("proxy"): continue
        a = out.setdefault(role_of(r.get("entity")), {}).setdefault(str(r.get("model") or "?"), {"tokens": 0, "cache_read": 0, "prompt": 0})
        for k in a:
            v = r.get(k)
            a[k] += v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0
    return {r: {m: {k: round(v) for k, v in a.items()} for m, a in ms.items()} for r, ms in out.items()}

def of_day(rows, day):
    """#4965 pure: only the rows whose time falls in the local day `day` (YYYY-MM-DD, the PC's Israel day). The usage tick reads the last 24 h,
    which crosses midnight: yesterday's rows belong to yesterday's entry, not today's. A row with no usable time is kept."""
    try: lo = time.mktime(time.strptime(day, "%Y-%m-%d"))
    except (ValueError, TypeError): return list(rows or [])
    hi = lo + 86400
    out = []
    for r in rows or []:
        ts = r.get("ts")
        if isinstance(ts, (int, float)) and not isinstance(ts, bool) and not lo <= ts < hi: continue
        out.append(r)
    return out

def load(runs=None):
    try: d = json.loads((Path(runs or RUNS) / NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {"days": {}}
    return d if isinstance(d, dict) and isinstance(d.get("days"), dict) else {"days": {}}

def save_day(day, roles, runs=None, now=None):
    """Replace `day`'s entry, drop days older than KEEP_DAYS. Never raises; -> the state."""
    st = load(runs); st["days"][day] = roles
    keep = sorted(st["days"])[-KEEP_DAYS:]
    st["days"] = {d: st["days"][d] for d in keep}
    try:
        p = Path(runs or RUNS); p.mkdir(exist_ok=True)
        (p / NAME).write_text(json.dumps(st), encoding="utf-8")
    except OSError: pass
    return st

def week(st):
    """Pure: -> {role: {tokens, cache_read, prompt, models: {model: tokens}, hit}} summed over the saved days; hit = cache-hit share % or None."""
    out = {}
    for roles in (st.get("days") or {}).values():
        for role, ms in (roles or {}).items():
            a = out.setdefault(role, {"tokens": 0, "cache_read": 0, "prompt": 0, "models": {}})
            for m, v in (ms or {}).items():
                a["tokens"] += v.get("tokens", 0); a["cache_read"] += v.get("cache_read", 0); a["prompt"] += v.get("prompt", 0)
                a["models"][m] = a["models"].get(m, 0) + v.get("tokens", 0)
    for a in out.values(): a["hit"] = 100.0 * a["cache_read"] / a["prompt"] if a["prompt"] else None
    return out

def line(st, n=6):
    """ONE line: the top n roles of the saved days by tokens, with their cache-hit share. '' when nothing is saved."""
    w = week(st)
    if not w: return ""
    top = sorted(w.items(), key=lambda kv: -kv[1]["tokens"])[:n]
    days = len(st.get("days") or {})
    return f"ROLES {days}d tokens (cache-hit share): " + " · ".join(
        "%s %.0fk (%s)" % (r, a["tokens"] / 1000, "?" if a["hit"] is None else "%.0f%%" % a["hit"]) for r, a in top)

if __name__ == "__main__":
    print(line(load()) or "no per-role data yet")
