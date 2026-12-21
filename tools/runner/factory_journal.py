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
HISTORY AND TRIM (#2895): the live file `events.jsonl` is rotated to `events.<epoch>.jsonl` (the rotation time) when it was STARTED a day ago (by the append clock in its first event id, not by the event time: a backfilled event is dated weeks back but written now) or at SEGMENT_BYTES, so a
file holds about a day. Files are dropped ONLY by age: when the whole file is older than KEEP_DAYS (90 days). The total size is capped at MAX_BYTES (150 MB, about
100x the 1.5 MB a day the factory writes now); the cap is only a safety net: if it ever had to drop a file younger than KEEP_DAYS, `journal/trim.json` says so
(`early: true`, how old the dropped history was) and `info()` returns it. One event is at most 2 KB; every replace is atomic (temp file + os.replace).
PRIVACY (refused with `Refused`, nothing is stored): field names or values that look like prompts, credentials, personal data or the kid's name
(secret words as whole parts of a detail key, known key/token/password shapes, emails, phone numbers, long free text, the names list of scrub.py). Short scalars only. Never play data (#786).
READER: `read(since, until, source, severity, min_severity, worker, task, event, correlation_id, limit)` -> list of events across ALL files, oldest first by event time
(limit keeps the newest); a damaged line is skipped; files that end before `since` are not even opened. `newest_ts()` = the time of the newest event (cheap). Command line: `python3 tools/runner/factory_journal.py [--source s] [--event e] [--worker w] [--task n] [--severity s] [--limit n]`."""
import atomic_io as AW
import argparse, json, os, re, sys, time, uuid
from pathlib import Path
try: import fcntl
except ImportError: fcntl = None            # Windows PC: msvcrt lock below

HERE = Path(__file__).resolve().parent
SEVERITIES = ("debug", "info", "warn", "error", "critical")
MAX_BYTES = 150_000_000        # the whole store (all files); a safety net, the real limit is the age (KEEP_DAYS)
SEGMENT_BYTES = 1_000_000      # a live file is rotated at this size ...
ROTATE_AGE_S = 86400           # ... or when its first event is this old
KEEP_DAYS = 90                 # history kept (#2895); a file whose whole content is older is deleted
MAX_EVENT_BYTES = 2048         # one event
KEEP_AFTER_TRIM = 0.75         # the size cap drops files down to this part of it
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

def private_names():
    """#3862 the private names the writer refuses (public: other modules check a value the same way, they do not reach into the helpers above)."""
    return _names()

def check_text(label, s, names=None):
    """#3862 the writer's own text check, public: raises Refused when `s` is too long, looks like a credential or personal data, or holds a private name (`names` None = the current list)."""
    _check_text(label, s, private_names() if names is None else names)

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

SEG_RE = re.compile(r"^events\.(\d{9,12})\.jsonl$")

def _segments(path):
    """-> [(rotated_epoch, Path)] of the rotated files next to the live file, oldest first."""
    out = []
    try:
        for f in path.parent.iterdir():
            m = SEG_RE.match(f.name)
            if m: out.append((int(m[1]), f))
    except OSError: pass
    return sorted(out)

def _first_ts(path):
    """Time of the first event of a file (None = empty or unreadable). Reads one line."""
    try:
        with open(path, "rb") as f: ln = f.readline(4096)
        t = json.loads(ln).get("ts")
        return t if isinstance(t, (int, float)) and not isinstance(t, bool) else None
    except (OSError, ValueError, AttributeError): return None

def _started(path):
    """When the live file was STARTED: the append time stamped in the id of its first event (`<ms hex>-<rand>`), never that event's own time (a backfilled event is dated
    weeks back but written now, and must not make the file look old, #2902 review). None = empty or unreadable."""
    try:
        with open(path, "rb") as f: ln = f.readline(4096)
        return int(json.loads(ln)["id"].split("-")[0], 16) / 1000
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError): return None

def _rotate(path, now):
    """The live file becomes `events.<now>.jsonl` (a rename: atomic; the next append creates a fresh live file)."""
    n = int(now)
    while (path.parent / f"events.{n}.jsonl").exists(): n += 1
    try: os.replace(path, path.parent / f"events.{n}.jsonl")
    except OSError: pass

def _note_trim(path, now, dropped, early, oldest_age_days):
    """journal/trim.json: the last time files were dropped (a plain file, not an event, so the journal itself stays the neutral history)."""
    try:
        AW.write_text(path.parent / "trim.json", json.dumps({"at": int(now), "files": dropped, "early": early, "oldest_dropped_age_days": oldest_age_days, "keep_days": KEEP_DAYS}))
    except OSError: pass

def _trim(path, need, max_bytes, now, keep_days=KEEP_DAYS):
    """Drop whole rotated files: first those older than keep_days, then (only if the total is still over max_bytes) the oldest ones down to 75 % of it, and say so
    in trim.json when that dropped history younger than keep_days. The live file is never dropped here."""
    segs = _segments(path)
    cut = now - keep_days * 86400
    drop = [(t, f) for t, f in segs if t < cut]
    keep = [(t, f) for t, f in segs if t >= cut]
    def size(f):
        try: return f.stat().st_size
        except OSError: return 0
    total = sum(size(f) for _, f in keep) + (size(path) if path.exists() else 0) + need
    early = []
    if total > max_bytes:
        while keep and total > max_bytes * KEEP_AFTER_TRIM:
            t, f = keep.pop(0); total -= size(f); early.append((t, f))
    gone = drop + early
    for _, f in gone:
        try: f.unlink()
        except OSError: pass
    if gone: _note_trim(path, now, len(gone), bool(early), int((now - min(t for t, _ in gone)) / 86400))

def info(runs=None):
    """-> {files, bytes, oldest_ts, newest_ts, keep_days, max_bytes, last_trim}: what the store holds and the last time files were dropped (None = never)."""
    path = store_path(runs); files = [f for _, f in _segments(path)] + ([path] if path.exists() else [])
    ts = [t for t in (_first_ts(f) for f in files) if t is not None]
    try: last = json.loads((path.parent / "trim.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): last = None
    return {"files": len(files), "bytes": sum(f.stat().st_size for f in files if f.exists()), "oldest_ts": min(ts) if ts else None, "newest_ts": newest_ts(runs),
            "keep_days": KEEP_DAYS, "max_bytes": MAX_BYTES, "last_trim": last}

def _last_ts(f):
    """Newest event time of a file by its last lines (None = none readable)."""
    try:
        with open(f, "rb") as fh:
            fh.seek(0, 2); n = fh.tell(); fh.seek(max(0, n - 8192)); tail = fh.read()
    except OSError: return None
    best = None
    for ln in tail.splitlines()[-20:]:
        try: t = json.loads(ln).get("ts")
        except (ValueError, AttributeError): continue
        if isinstance(t, (int, float)) and not isinstance(t, bool) and (best is None or t > best): best = t
    return best

def _sidecar(path): return path.parent / "newest.json"

def _bump_newest(path, ts):
    """newest.json = the newest event time ever stored (a backfilled old event at the end of a file must not look like the newest one). Called under the lock."""
    try: cur = json.loads(_sidecar(path).read_text(encoding="utf-8")).get("ts")
    except (OSError, ValueError, AttributeError): cur = None
    if isinstance(cur, (int, float)) and cur >= ts: return
    try:
        AW.write_text(_sidecar(path), json.dumps({"ts": ts}))
    except OSError: pass

def newest_ts(runs=None):
    """Time of the newest event of the store (None = empty): newest.json, else the end of the live file / the newest rotated file."""
    path = store_path(runs)
    try:
        t = json.loads(_sidecar(path).read_text(encoding="utf-8")).get("ts")
        if isinstance(t, (int, float)) and not isinstance(t, bool): return t
    except (OSError, ValueError, AttributeError): pass
    for f in [path] + [f for _, f in reversed(_segments(path))][:1]:
        t = _last_ts(f)
        if t is not None: return t
    return None

def append(source, event, severity="info", worker=None, task=None, correlation_id=None, detail=None, ts=None,
           runs=None, max_bytes=MAX_BYTES, max_event_bytes=MAX_EVENT_BYTES, segment_bytes=SEGMENT_BYTES, keep_days=KEEP_DAYS, now=None):
    """THE writer. Validates, then appends ONE line. -> the stored event dict. Raises Refused (nothing stored) on a bad or sensitive event."""
    names = _names()
    if severity not in SEVERITIES: raise Refused(f"severity must be one of {SEVERITIES}")
    if ts is not None and (isinstance(ts, bool) or not isinstance(ts, (int, float))): raise Refused("ts: epoch seconds")
    t_now = time.time() if now is None else now      # the append clock: stamped in the id, decides the age rotation and the trim
    ev = {"id": f"{int(t_now * 1000):x}-{uuid.uuid4().hex[:8]}", "ts": ts if ts is not None else t_now,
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
        seg = max(1, min(segment_bytes, max_bytes // 8))          # a small cap (tests) gets small files, so dropping a file is possible
        if size:
            first = _started(path)
            if size + len(line) > seg or (first is not None and t_now - first >= ROTATE_AGE_S): _rotate(path, t_now); size = 0
        _trim(path, len(line), max_bytes, t_now, keep_days)
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try: os.write(fd, line)
        finally: os.close(fd)
        _bump_newest(path, ev["ts"])
    finally: fh.close()
    return ev

def append_ms(e):
    """#3736 the append clock of an event in ms (the hex prefix of its id), 0 when the id has none."""
    try: return int(str(e.get("id", "")).split("-")[0], 16)
    except ValueError: return 0

def read(since=None, until=None, source=None, severity=None, min_severity=None, worker=None, task=None, event=None,
         correlation_id=None, limit=None, runs=None, appended_after=None):
    """THE reader. Filters combine with AND. since/until: epoch seconds (ts >= since, ts < until). Reads the live file and every rotated file (a rotated file
    that ended before `since` is skipped). -> events, oldest first by event time; limit keeps the newest.
    #3736 appended_after (ms, inclusive): only events APPENDED at or after that clock (an event dated weeks back but written now counts); only the files rotated since then are opened. Use it instead of `since`."""
    path = store_path(runs)
    if appended_after is not None: since = appended_after / 1000 - 1
    files = [(t, f) for t, f in _segments(path) if since is None or t >= since] + [(None, path)]
    floor = SEVERITIES.index(min_severity) if min_severity in SEVERITIES else 0
    want_task = None if task is None else str(task)
    out = []
    for _, f in files:
        try: raw = f.read_bytes().decode("utf-8", "replace")
        except OSError: continue                       # missing = empty store, or a file trimmed while we read
        for ln in raw.splitlines():
            try: e = json.loads(ln)
            except ValueError: continue
            if not isinstance(e, dict) or not isinstance(e.get("ts"), (int, float)): continue
            if appended_after is not None: 
                if append_ms(e) < appended_after: continue
            elif since is not None and e["ts"] < since: continue
            if until is not None and e["ts"] >= until: continue
            if source is not None and e.get("source") != source: continue
            if severity is not None and e.get("severity") != severity: continue
            if e.get("severity") in SEVERITIES and SEVERITIES.index(e["severity"]) < floor: continue
            if worker is not None and e.get("worker") != worker: continue
            if want_task is not None and str(e.get("task")) != want_task: continue
            if event is not None and e.get("event") != event: continue
            if correlation_id is not None and e.get("correlation_id") != correlation_id: continue
            out.append(e)
    if len(files) > 1 or any(out[i]["ts"] > out[i + 1]["ts"] for i in range(len(out) - 1)): out.sort(key=lambda e: e["ts"])      # stable: equal times keep their order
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
