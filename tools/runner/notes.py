"""#1216 usage cut: non-urgent notes typed into the orchestrator are collected and sent as ONE message per interval.
Urgent ones (owner answers and questions, uppercase STUCK or stuck=N with N>0 (#1587: a "stuck=0" pass line is not urgent), P0, ALARM, NEEDS YOU, PHONE PUSH, DUE REACHED) still go at once. Config: `orch_notes_batch`
(true; false = every note at once, the old behaviour) and `orch_notes_minutes` (30). The watchdog tick calls flush().
State: .runs/orch_notes.json = {"first": ts, "items": [text, ...]}. A failed send keeps the notes for the next flush."""
import json, re, time

URGENT = re.compile(r"OWNER|(?-i:STUCK)|stuck=[1-9]|\bP0\b|ALARM|NEEDS YOU|PHONE PUSH|DUE REACHED", re.I)

def urgent(text): return bool(URGENT.search(text or ""))

def _path(path=None):
    if path: return path
    import runner as R
    return R.RUNS / "orch_notes.json"

def _cfg(on, every_min):
    if on is None or every_min is None:
        import runner as R
        on = bool(R.CFG.get("orch_notes_batch", True)) if on is None else on
        every_min = float(R.CFG.get("orch_notes_minutes", 30)) if every_min is None else every_min
    return on, every_min

def _load(path):
    try: d = json.loads(path.read_text(encoding="utf-8")); return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def _save(path, d):
    try: path.parent.mkdir(parents=True, exist_ok=True); path.write_text(json.dumps(d), encoding="utf-8")
    except OSError: pass

def _pace_factor(now):
    """#1337: non-urgent control notes wait 2x ahead of the daily pace, 4x far ahead (urgent ones never wait); 1 on any error."""
    try:
        import pace; return pace.wake_factor(pace.load(), now)
    except Exception: return 1

def note(text, send, now=None, path=None, every_min=None, on=None):
    """send(text)->rc. Urgent or batching off -> send now, rc returned; else queued, returns 0."""
    on, every_min = _cfg(on, every_min)
    if not on or urgent(text): return send(text)
    p = _path(path); d = _load(p); now = time.time() if now is None else now
    d.setdefault("first", now); d.setdefault("items", []).append(text)
    _save(p, d)
    return 0

def flush(send, now=None, path=None, every_min=None, on=None):
    """-> number of notes sent (0 when too early, empty, or the send failed: they stay queued)."""
    on, every_min = _cfg(on, every_min)
    p = _path(path); d = _load(p); items = d.get("items") or []
    now = time.time() if now is None else now
    if not items: return 0
    if on and now - d.get("first", now) < every_min * 60 * _pace_factor(now): return 0
    text = f"NOTES ({len(items)}, batched #1216):\n- " + "\n- ".join(items)
    if send(text) not in (0, None): return 0
    _save(p, {})
    return len(items)
