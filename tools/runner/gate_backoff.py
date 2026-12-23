"""#4974: an owner gate that stays unreadable is not retried every pass. 3 unreadable reads of a PR's gate in a row -> the next try is 30 min later and ONE line goes to
the orchestrator; a single unreadable read still retries at once. A readable gate (open, held or closed) clears the count. State: RUNS/gate_unreadable.json {pr: {count, until, alarmed}}.
All functions take the runs folder, never raise (a state file that cannot be written means 'no back-off', as before)."""
import json, time
from pathlib import Path

AFTER = 3          # unreadable passes in a row before the back-off
WAIT_S = 1800      # then the next try is this much later
FILE = "gate_unreadable.json"

def _load(runs):
    try: d = json.loads((Path(runs) / FILE).read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def _save(runs, d):
    try:
        p = Path(runs) / FILE
        if d: Path(runs).mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(d), encoding="utf-8")
        else: p.unlink(missing_ok=True)
    except OSError: pass

def unreadable(pr, runs, tell=None, now=None, after=AFTER, wait_s=WAIT_S):
    """One unreadable read of the gate of PR pr. From the `after`-th in a row the next try waits wait_s; the alarm line (tell(text)) goes out once per run of misses. -> the count."""
    now = time.time() if now is None else now
    d = _load(runs); e = d.get(str(pr)) or {}
    c = int(e.get("count", 0)) + 1
    e = {"count": c, "until": now + wait_s if c >= after else 0, "alarmed": bool(e.get("alarmed"))}
    if c >= after and not e["alarmed"]:
        e["alarmed"] = True
        if tell:
            try: tell(f"PR #{pr}: its owner gate was unreadable {c} passes in a row; the next try is in {wait_s // 60} min (#4974). Look at the read: gh issue and the questions issue.")
            except Exception: pass
    d[str(pr)] = e; _save(runs, d)
    return c

def readable(pr, runs):
    """The gate of PR pr was read: forget its misses."""
    d = _load(runs)
    if d.pop(str(pr), None) is not None: _save(runs, d)

def backing_off(pr, runs, now=None):
    """True while PR pr waits out its back-off (nothing starts for it)."""
    now = time.time() if now is None else now
    e = _load(runs).get(str(pr))
    return bool(e) and float(e.get("until") or 0) > now

def any_waiting(runs, now=None):
    """Cheap check before a lookup: is any PR waiting out a back-off right now."""
    now = time.time() if now is None else now
    return any(float(e.get("until") or 0) > now for e in _load(runs).values() if isinstance(e, dict))
