#!/usr/bin/env python3
"""#2757 (epic 2756, part 1/5) Factory journal: ONE append-only, timestamped event history with ONE writer and ONE reader.
Pure code, no AI, no network, no gh, no D1: this part only writes and reads a local file (so no D1 budget check applies here, #2623).

WHERE IT LIVES: `<RUNNER_RUNS>/journal/events.jsonl` (default tools/runner/.runs/, gitignored; the `.runs` folder of the PC that runs the factory,
next to board.json, usage.json, main_ci.json). One JSON object per line, oldest first. Lock file `events.lock` next to it.

HOW LATER PARTS GET IT TO THE CONSOLE (parts 2-5 of #2756): a reader job calls `read(since=..., min_severity=...)` and pushes ONLY the newest events
(a small page, not the file) through the existing console push (console_state.tick / console_mirror, the console state push -> D1) at its existing
cadence, never per event and never polling the file from the cloud. Any new D1 read or write there passes the D1 budget check (tools/runner/d1_budget.json).

WRITERS (every Factory component uses the same call):
    import factory_journal as J
    J.append(source="runner", event="lane_started", severity="info", worker="w1", task=2757, correlation_id=None, detail={"lane": "pack"})
Event = {id, ts (event time, epoch s), source, severity, event, correlation_id, worker?, task?, detail?}. A missing correlation_id is generated.
Several writers at once are safe: an exclusive flock on events.lock around every append/trim; each event is ONE write of one full line.
SIZE CAP: the file never grows above `max_bytes` (default 2 MB); when a new event would not fit, the OLDEST lines are dropped (down to ~75 %), the file is
replaced atomically (temp file + os.replace), so a reader never sees a half file. One event is at most 2 KB.
PRIVACY (refused with `Refused`, nothing is stored): field names or values that look like prompts, credentials, personal data or the kid's name
(secret words as whole parts of a detail key, known key/token/password shapes, emails, phone numbers, long free text, the names list of scrub.py). Short scalars only. Never play data (#786).
READER: `read(since, until, source, severity, min_severity, worker, task, event, correlation_id, limit)` -> list of events, oldest first (limit keeps the newest);
a damaged line is skipped. Command line: `python3 tools/runner/factory_journal.py [--source s] [--event e] [--worker w] [--task n] [--severity s] [--limit n]`."""
import argparse, json, os, re, sys, time, uuid
from pathlib import Path
try: import fcntl
except ImportError: fcntl = None            # Windows PC: msvcrt lock below

HERE = Path(__file__).resolve().parent
SEVERITIES = ("debug", "info", "warn", "error", "critical")
MAX_BYTES = 2_000_000          # the whole store
MAX_EVENT_BYTES = 2048         # one event
KEEP_AFTER_TRIM = 0.75
MAX_DETAIL_KEYS = 12
MAX_STR = 120

ID_RE = re.compile(r"^[A-Za-z0-9_.:#/-]{1,64}$")
# Secret-looking detail KEYS: whole words of the key only (split on _ - . and camelCase), never substrings: `input_tokens`, `context_pct`, `ip_address` are telemetry.
# A key ending in a counter word (`message_count`, `child_pid`, `token_len`) is a number about the thing, not the thing.
BAD_WORDS = frozenset("prompt authorization secret passwd password credential credentials cookie email phone kid child answer answers transcript message body content text token "
                      "apikey privatekey secretkey accesskey sshkey emailaddress homeaddress streetaddress".split())
COUNTER_WORDS = frozenset("count num total len length size bytes pct ms age pid id".split())
BAD_VALUE = re.compile(
    r"(?i)(\bsk-[A-Za-z0-9_-]{8,}|\bgh[pousr]_[A-Za-z0-9]{16,}|github_pat_\w{10,}|\bAKIA[0-9A-Z]{12,}|\bbearer\s+\S{8,}"
    r"|[\w.+-]+@[\w-]+\.[\w.-]+|-----BEGIN [A-Z ]*KEY|(?:passw\w*|secret|token|api[_-]?key)\s*[=:]"
    r"|\+\d[\d -]{8,}\d|(?<!\d)\(?\d{2,3}\)?[ -]\d{3}[ -]\d{3,4}(?!\d)|(?<![\w.])0[2-9]\d{8}(?!\w))")
# No generic "long unbroken run" rule: uuid hex, commit SHAs and cloud session ids are normal Factory ids (review of #2767).

def bad_key(k):
    parts = [w.lower() for w in re.split(r"[_.\-]+|(?<=[a-z0-9])(?=[A-Z])", k) if w]
    if len(parts) > 1 and parts[-1] in COUNTER_WORDS: return False
    return any(w in BAD_WORDS for w in parts) or any(a + b in BAD_WORDS for a, b in zip(parts, parts[1:]))

class Refused(ValueError):
    """The event was not stored: bad shape, too big, or it looks like it holds a prompt, a credential or personal data."""

def runs_dir(): return Path(os.environ.get("RUNNER_RUNS") or HERE / ".runs")
def store_path(runs=None): return Path(runs or runs_dir()) / "journal" / "events.jsonl"

def _names():
    try:
        import scrub
        return [n.lower() for n in scrub.names() if len(n) >= 2]
    except Exception: return []

def _check_text(label, s, names):
    if len(s) > MAX_STR: raise Refused(f"{label}: text longer than {MAX_STR} (a prompt or free text does not belong in the journal)")
    if BAD_VALUE.search(s): raise Refused(f"{label}: looks like a credential or personal data")
    low = s.lower()
    if any(n in low for n in names): raise Refused(f"{label}: holds a private name")

def _ident(label, v, names, required=False):
    if v is None or v == "":
        if required: raise Refused(f"{label} is required")
        return None
    if isinstance(v, bool) or not isinstance(v, (str, int)): raise Refused(f"{label}: a short id (text or number) only")
    s = str(v)
    if not ID_RE.match(s): raise Refused(f"{label}: not a short id")
    _check_text(label, s, names)
    return v if isinstance(v, int) else s

def _detail(d, names):
    if d is None: return None
    if not isinstance(d, dict): raise Refused("detail: a flat dict only")
    if len(d) > MAX_DETAIL_KEYS: raise Refused(f"detail: more than {MAX_DETAIL_KEYS} keys")
    out = {}
    for k, v in d.items():
        k = str(k)
        if not re.match(r"^[A-Za-z0-9_.-]{1,40}$", k): raise Refused(f"detail key {k[:20]!r}: not a short name")
        if bad_key(k): raise Refused(f"detail key {k!r}: a field of this kind (prompt, credential, personal data) is not stored")
        if isinstance(v, str): _check_text(f"detail.{k}", v, names)
        elif v is not None and not isinstance(v, (bool, int, float)): raise Refused(f"detail.{k}: scalars only (no nested data)")
        out[k] = v
    return out

def _lock(path):
    """Exclusive lock on events.lock (a separate file: the store itself is replaced when trimmed). -> an open handle; close it to unlock."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(path.parent / "events.lock", "a+b")
    if fcntl: fcntl.flock(fh, fcntl.LOCK_EX)
    else:
        import msvcrt
        while True:
            try: fh.seek(0); msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1); break
            except OSError: time.sleep(0.05)
    return fh

def _trim(path, need, max_bytes):
    """Drop the oldest whole lines so the file plus `need` more bytes is at most max_bytes * 75 %; atomic replace."""
    try: raw = path.read_bytes()
    except OSError: return
    lines = raw.splitlines(keepends=True)
    keep, size = [], 0
    for ln in reversed(lines):
        if size + len(ln) + need > max_bytes * KEEP_AFTER_TRIM: break
        keep.append(ln); size += len(ln)
    tmp = path.with_name(f"events.{os.getpid()}.tmp")
    tmp.write_bytes(b"".join(reversed(keep)))
    os.replace(tmp, path)

def append(source, event, severity="info", worker=None, task=None, correlation_id=None, detail=None, ts=None,
           runs=None, max_bytes=MAX_BYTES, max_event_bytes=MAX_EVENT_BYTES):
    """THE writer. Validates, then appends ONE line. -> the stored event dict. Raises Refused (nothing stored) on a bad or sensitive event."""
    names = _names()
    if severity not in SEVERITIES: raise Refused(f"severity must be one of {SEVERITIES}")
    if ts is not None and (isinstance(ts, bool) or not isinstance(ts, (int, float))): raise Refused("ts: epoch seconds")
    ev = {"id": f"{int(time.time() * 1000):x}-{uuid.uuid4().hex[:8]}", "ts": ts if ts is not None else time.time(),
          "source": _ident("source", source, names, True), "severity": severity, "event": _ident("event", event, names, True),
          "correlation_id": _ident("correlation_id", correlation_id, names) or uuid.uuid4().hex[:12]}
    w, t, d = _ident("worker", worker, names), _ident("task", task, names), _detail(detail, names)
    if w is not None: ev["worker"] = w
    if t is not None: ev["task"] = t
    if d: ev["detail"] = d
    line = (json.dumps(ev, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    if len(line) > max_event_bytes: raise Refused(f"event is {len(line)} bytes, the limit is {max_event_bytes}")
    path = store_path(runs)
    fh = _lock(path)
    try:
        try: size = path.stat().st_size
        except OSError: size = 0
        if size + len(line) > max_bytes: _trim(path, len(line), max_bytes)
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try: os.write(fd, line)
        finally: os.close(fd)
    finally: fh.close()
    return ev

def read(since=None, until=None, source=None, severity=None, min_severity=None, worker=None, task=None, event=None,
         correlation_id=None, limit=None, runs=None):
    """THE reader. Filters combine with AND. since/until: epoch seconds (ts >= since, ts < until). -> events, oldest first; limit keeps the newest."""
    try: raw = store_path(runs).read_bytes().decode("utf-8", "replace")
    except OSError: return []
    floor = SEVERITIES.index(min_severity) if min_severity in SEVERITIES else 0
    want_task = None if task is None else str(task)
    out = []
    for ln in raw.splitlines():
        try: e = json.loads(ln)
        except ValueError: continue
        if not isinstance(e, dict) or not isinstance(e.get("ts"), (int, float)): continue
        if since is not None and e["ts"] < since: continue
        if until is not None and e["ts"] >= until: continue
        if source is not None and e.get("source") != source: continue
        if severity is not None and e.get("severity") != severity: continue
        if e.get("severity") in SEVERITIES and SEVERITIES.index(e["severity"]) < floor: continue
        if worker is not None and e.get("worker") != worker: continue
        if want_task is not None and str(e.get("task")) != want_task: continue
        if event is not None and e.get("event") != event: continue
        if correlation_id is not None and e.get("correlation_id") != correlation_id: continue
        out.append(e)
    return out[-limit:] if limit else out

def main(argv=None):
    ap = argparse.ArgumentParser(description="print journal events (read only)")
    for a in ("source", "severity", "min-severity", "worker", "task", "event", "correlation-id"): ap.add_argument("--" + a)
    ap.add_argument("--since", type=float); ap.add_argument("--until", type=float); ap.add_argument("--limit", type=int, default=50)
    a = ap.parse_args(argv)
    for e in read(since=a.since, until=a.until, source=a.source, severity=a.severity, min_severity=a.min_severity, worker=a.worker,
                  task=a.task, event=a.event, correlation_id=a.correlation_id, limit=a.limit): print(json.dumps(e, ensure_ascii=False))
    return 0

if __name__ == "__main__": sys.exit(main())
