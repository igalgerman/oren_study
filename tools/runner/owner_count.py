"""#5487 How many things reach the owner: distinct asks (question / merge-ok cards) and owner steps (to-do items) per Israel day, each counted once.
Above the limit (config `owner_asks_day_max`, default 5) ONE alarm a day goes out through alerts.py (never a message to the owner). Numbers and ids only.
State: <runner runs>/owner_count.json {days: {day: {key: kind}}, alarmed: day}. CLI: python3 tools/runner/owner_count.py  (the last 14 days)."""
import collections, json, os, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import israel_time

DEFAULT_LIMIT = 5
KEEP_DAYS = 14

def _runner():
    import runner as R
    return R

def _path(path): return Path(path) if path else _runner().RUNS / "owner_count.json"
def _limit(limit): return int(_runner().CFG.get("owner_asks_day_max", DEFAULT_LIMIT)) if limit is None else limit

def _load(path):
    try: d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    return d if isinstance(d, dict) else {}

def _kinds(rows):
    return ", ".join(f"{n} {k}" for k, n in sorted(collections.Counter(rows.values()).items()))

def _alarm(day, text):
    if os.environ.get("OREN_TEST") == "1": return
    import alerts; alerts.raise_alarm("OWNER-ASKS-HIGH", day, text)

def note(kind, key, now=None, path=None, limit=None, alarm=None):
    """Count one ask ('question' | 'merge-ok' | 'step'). -> today's count. Never raises: counting never stops an ask."""
    try:
        now = time.time() if now is None else now
        p, limit, day = _path(path), _limit(limit), israel_time.day(now)
        st = _load(p); days = st.get("days") or {}
        today = days.get(day) or {}
        if any(key in rows for rows in days.values()): return len(today)
        today[key] = kind; days[day] = today
        st["days"] = {d: days[d] for d in sorted(days)[-KEEP_DAYS:]}
        over = len(today) > limit and st.get("alarmed") != day
        if over: st["alarmed"] = day
        p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(st), encoding="utf-8")
        if over: (alarm or _alarm)(day, f"OWNER ASKS: {len(today)} today, above the limit {limit} ({_kinds(today)}). Orchestrator: decide the reversible ones yourself and keep the rest for the one daily round.")
        return len(today)
    except Exception: return 0

def report(now=None, path=None, limit=None):
    limit = _limit(limit); days = _load(_path(path)).get("days") or {}
    return "\n".join(f"{d}: {len(r)} ({_kinds(r)})" + (f" OVER LIMIT {limit}" if len(r) > limit else "") for d, r in sorted(days.items())) or "no owner asks counted yet"

if __name__ == "__main__": print(report())
