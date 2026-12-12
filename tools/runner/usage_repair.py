"""#3602: the usage reading repairs itself. usage.json is written by the panel's reader (tools/mods/oren-lanes: lanes.ts usageJson, every 60 s); `checked_at` is the last time
it read the numbers successfully (it moves on EVERY good read; `read_at` moves only when a number changes, so it stands still all night with a healthy reader).
Older than MAX_AGE_S: ask the reader again (.runs/usage_reread.request, which register.tsx honours: a stuck refresh is replaced; at most every ASK_EVERY_S, ASKS times), then ONE alarm; a fresh read clears all.
Called every minute by watchdog.usage_repair_tick (inside use_it_tick). Pure: step(usage, now, st) -> (action, st) with action None | 'retry' | 'alarm' | 'clear'. No network, no gh."""
import json
from pathlib import Path

MAX_AGE_S = 30 * 60      # the same limit as the panel's health row (the panel's health row)
ASK_EVERY_S = 5 * 60
ASKS = 3

def _epoch(ra):
    """an epoch number or an ISO string -> epoch seconds, else None."""
    if isinstance(ra, bool): return None
    if isinstance(ra, (int, float)): return float(ra)
    if isinstance(ra, str) and ra:
        from datetime import datetime
        try: return datetime.fromisoformat(ra.replace("Z", "+00:00")).timestamp()
        except ValueError: return None
    return None

def read_at_of(usage):
    """usage.json -> epoch seconds of the last SUCCESSFUL read (checked_at; an older file without it: its write time `at`), or None. Never `read_at` (it moves only when a value changes)."""
    if not isinstance(usage, dict): return None
    t = _epoch(usage.get("checked_at"))
    return t if t is not None else _epoch(usage.get("at"))

def step(usage, now, st):
    ra = read_at_of(usage); st = dict(st or {})
    if usage is None or ra is None or now - ra <= MAX_AGE_S:
        if st.get("asks") or st.get("alarmed"): return "clear", {}
        return None, st
    st["since"] = st.get("since") or ra; st["age"] = now - ra
    if st.get("asks", 0) < ASKS:
        if now - st.get("asked_at", 0) < ASK_EVERY_S: return None, st
        st["asks"] = st.get("asks", 0) + 1; st["asked_at"] = now
        return "retry", st
    if not st.get("alarmed") and now - st.get("asked_at", 0) >= ASK_EVERY_S:      # the last ask had its 5 min and the reading did not move
        st["alarmed"] = True
        return "alarm", st
    return None, st

def why(st):
    return f"the usage numbers were last read {int(st.get('age', 0) / 60)} min ago (limit {MAX_AGE_S // 60} min)"

def ask(runs, now, st):
    """The request the reader looks for: .runs/usage_reread.request. Never raises."""
    try: (Path(runs) / "usage_reread.request").write_text(json.dumps({"at": int(now), "n": st.get("asks", 1)}), encoding="utf-8")
    except OSError: pass
