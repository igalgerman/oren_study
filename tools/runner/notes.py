"""#1213: notes typed into the orchestrator (`hc send orchestrator`) cost its context. Non-urgent ones are queued in
.runs/orch_notes.json and sent as ONE message every `orch_notes_batch_min` minutes (config.toml; the watchdog calls flush()).
Urgent ones (owner answers and questions, STUCK, P0, alarms, anything that needs the owner or a refresh) go at once.
send(text, send_fn, runs) -> rc of send_fn (0 when queued). flush(send_fn, runs) -> True when a batch was sent."""
import json, re, time
from pathlib import Path

URGENT = re.compile(r"^(STUCK|NEEDS YOU|ALARM|HANDOFF ALARM|REFRESH FAILED|REFRESH:)|\bP0\b|\bSTUCK\b|owner answered|owner question|ALARM", re.I)

def urgent(text):
    return bool(URGENT.search(text or ""))

def _file(runs): return Path(runs) / "orch_notes.json"

def _load(runs):
    try:
        d = json.loads(_file(runs).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError): return {}

def _save(runs, d):
    Path(runs).mkdir(parents=True, exist_ok=True)
    _file(runs).write_text(json.dumps(d), encoding="utf-8")

def pending(runs): return _load(runs).get("notes", [])

def send(text, send_fn, runs, now=None, every_min=10):
    now = time.time() if now is None else now
    if urgent(text): return send_fn(text)
    d = _load(runs); d.setdefault("notes", []).append(text)
    d.setdefault("last", now)                 # first note of a quiet period: the interval starts now
    _save(runs, d); return 0

def flush(send_fn, runs, now=None, every_min=10):
    now = time.time() if now is None else now
    d = _load(runs); queued = d.get("notes", [])
    if not queued or now - d.get("last", now) < every_min * 60: return False
    if send_fn(f"NOTES ({len(queued)}, batched): " + " | ".join(queued)) not in (0, None): return False
    _save(runs, {"last": now, "notes": []}); return True
