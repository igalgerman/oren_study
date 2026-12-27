"""#1216 usage cut: non-urgent notes typed into the orchestrator are collected and sent as ONE message per interval.
Urgent ones (owner answers and questions, uppercase STUCK or stuck=N with N>0 (#1587: a "stuck=0" pass line is not urgent), P0, ALARM, NEEDS YOU, PHONE PUSH, DUE REACHED) still go at once. Config: `orch_notes_batch`
(true; false = every note at once, the old behaviour) and `orch_notes_minutes` (30). The watchdog tick calls flush().
State: .runs/orch_notes.json = {"first": ts, "items": [text, ...]}. A failed send keeps the notes for the next flush."""
import json, re, time

# #1759: INFO-ONLY message kinds (no action needed): ONE list. They are appended to the board file (.runs/orch_board.txt, one line each:
# `#<issue or -> <short text>`) instead of hc send; the orchestrator reads the board once per wake-up (`python3 tools/runner/notes.py board`).
# Action messages never match: QUESTION, TASK, anything urgent (URGENT below), or text that names a verdict/need.
INFO_ONLY = re.compile(r"^\s*(?:FYI\b|DONE\b|RESULT:\s*DONE\b|WATCHDOG:.*\b(?:restarted|recovered|resumed)\b|.*\bstuck=0\b)", re.I)
ACTION = re.compile(r"\bQUESTION\b|\bTASK\b|\bVERDICT\b|\bBLOCKED\b|\bFIX\b|\bNEEDS\b", re.I)
BOARD_MAX_CHARS = 160

URGENT = re.compile(r"OWNER|(?-i:STUCK)|stuck=[1-9]|\bP0\b|ALARM|NEEDS YOU|PHONE PUSH|DUE REACHED", re.I)

# #2885: a message that asks the owner to do something is never news: it is urgent (pushed at once, as a question) however it is worded
ASKS_OWNER = re.compile(r"(?i)\bowner (?:must|needs? to|has to|should|please)\b|\b(?:ask|asks|asking|tell|waiting for|needs?) the owner\b|\bfor the owner to\b|\bthe owner (?:to (?:click|run|approve|log|answer|decide|do))\b")

def asks_owner(text): return bool(ASKS_OWNER.search(text or ""))

def urgent(text): return bool(URGENT.search(text or "")) or asks_owner(text)

def info_only(text):
    """True for a message kind in INFO_ONLY that needs no action (never an urgent, QUESTION or TASK line)."""
    t = text or ""
    return bool(INFO_ONLY.search(t)) and not URGENT.search(t) and not ACTION.search(t) and not asks_owner(t)

def board_path(path=None):
    if path: return path
    import runner as R
    return R.RUNS / "orch_board.txt"

def board(text, path=None):
    """Append one board line: `#<issue or -> <short text>` (first #n of the text). Never raises; returns 0."""
    m = re.search(r"#(\d+)", text or "")
    line = ("#" + m.group(1) if m else "-") + " " + " ".join((text or "").split())[:BOARD_MAX_CHARS]
    try:
        p = board_path(path); p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8", newline="\n") as f: f.write(line + "\n")
    except OSError: pass
    return 0

def read_board(path=None):
    """The orchestrator's ONE read per wake-up: -> the board lines, and the board is emptied."""
    try:
        p = board_path(path); lines = p.read_text(encoding="utf-8").splitlines(); p.write_text("", encoding="utf-8")
        return [l for l in lines if l.strip()]
    except OSError: return []

def _path(path=None):
    if path: return path
    import runner as R
    return R.RUNS / "orch_notes.json"

def _cfg(on, every_min):
    if on is None or every_min is None:
        import runner as R
        on = bool(R.CFG.get("orch_notes_batch", True)) if on is None else on
        if every_min is None:      # #2875: the governor may batch the orchestrator's notes longer for a while (fewer wake-ups of a long session)
            every_min = float(R.CFG.get("orch_notes_minutes", 30))
            try: import gov_rules; every_min = gov_rules.param("orch_notes_minutes", every_min, runs=R.RUNS)
            except Exception: pass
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

# #4353: the same fact from the watchdog, the runner and the Slack bridge arrives ONCE (a duplicate inside DEDUP_MIN is dropped, never a model wake)
DEDUP_MIN = 60
FULL_SCAN_H = 24          # #4353: the delta read is the rule; one full scan of the board and lists a day stays

def fact_key(text):
    """The fact of a note without its head, ids, clock times and numbers: the same fact from two senders gets the same key."""
    t = re.sub(r"^\s*\[[^\]]*\]\s*", "", text or "")
    t = re.sub(r"\bm[0-9a-f]{6,12}\b|\d{1,2}:\d{2}(?::\d{2})?|\d{4}-\d{2}-\d{2}", "", t.lower())
    t = re.sub(r"\(\s*\)|\bat\s*$", "", t)
    t = re.sub(r"^(?:watchdog|runner|slack(?: bridge)?|bridge)\s*[:(\-]+\s*", "", " ".join(t.split()))
    return " ".join(t.split())[:140]

def _seen_path(path=None):
    if path: return path
    import runner as R
    return R.RUNS / "orch_seen.json"

def duplicate(text, now=None, path=None, window_min=DEDUP_MIN):
    """True when the same fact was already told inside window_min (and does not record again); else records it -> False."""
    p = _seen_path(path); d = _load(p); now = time.time() if now is None else now
    d = {k: v for k, v in d.items() if isinstance(v, (int, float)) and now - v < window_min * 60}
    k = fact_key(text)
    if k and k in d: _save(p, d); return True
    if k: d[k] = now
    _save(p, d); return False

def note(text, send, now=None, path=None, every_min=None, on=None, board_path_arg=None, seen_path=None):
    """send(text)->rc. Urgent or batching off -> send now, rc returned; else queued, returns 0. A duplicate fact is dropped (#4353)."""
    on, every_min = _cfg(on, every_min)
    if duplicate(text, now, seen_path): return 0
    if info_only(text): return board(text, board_path_arg)      # #1759: info-only kinds never wake or fill the session
    if not on or urgent(text): return send(text)
    p = _path(path); d = _load(p); now = time.time() if now is None else now
    d.setdefault("first", now); d.setdefault("items", []).append(text)
    _save(p, d)
    return 0

def flush(send, now=None, path=None, every_min=None, on=None, board_file=None):
    """#3346 -> number of notes handled (0 when too early or empty). Only an URGENT queued line is sent (never queued by note(), a safety net);
    every non-urgent note goes to the board file (orch_board.txt, `notes.py board`) and wakes no one. A failed urgent send keeps that line queued."""
    on, every_min = _cfg(on, every_min)
    p = _path(path); d = _load(p); items = d.get("items") or []
    now = time.time() if now is None else now
    if not items: return 0
    if on and now - d.get("first", now) < every_min * 60 * _pace_factor(now): return 0
    urg = [t for t in items if urgent(t)]
    for t in items:
        if t not in urg: board(t, board_file)
    if urg and send(f"NOTES ({len(urg)}, urgent):\n- " + "\n- ".join(urg)) not in (0, None):
        _save(p, {"first": d.get("first", now), "items": urg}); return 0
    _save(p, {})
    return len(items)

def _full_path(path=None):
    if path: return path
    import runner as R
    return R.RUNS / "orch_full_scan.json"

def delta(now=None, board_file=None, notes_file=None, full_file=None, full_h=FULL_SCAN_H):
    """#4353 the orchestrator's cheap first look: -> {"items": [changed lines], "full": bool}. Items = the board lines (emptied) + queued batched notes (kept for flush).
    Empty items and full False = nothing to do: the session does not wake the model. full is True once a day (or never scanned): then read the whole board and lists."""
    now = time.time() if now is None else now
    items = read_board(board_file) + list((_load(_path(notes_file)).get("items")) or [])
    fp = _full_path(full_file); last = _load(fp).get("last", 0)
    full = now - last >= full_h * 3600
    if full: _save(fp, {"last": now})
    return {"items": items, "full": full}

def short_items(items):
    """#5674: one line per item, at most BOARD_MAX_CHARS (a queued note keeps its whole text in orch_notes.json until the flush)."""
    out = [" ".join(str(t).split()) for t in items]
    return [t if len(t) <= BOARD_MAX_CHARS else t[:BOARD_MAX_CHARS - 1] + "…" for t in out]

def delta_lines(r, full=False):
    """What `notes.py delta [--full]` prints: one short line per item, or each queued note whole."""
    return [str(t) for t in r["items"]] if full else short_items(r["items"])

def pending(board_file=None, notes_file=None):
    """Count of changed items waiting (board lines + queued notes), WITHOUT emptying anything. 0 = no model wake."""
    try: b = [l for l in board_path(board_file).read_text(encoding="utf-8").splitlines() if l.strip()]
    except OSError: b = []
    return len(b) + len(_load(_path(notes_file)).get("items") or [])

if __name__ == "__main__":
    import sys
    a = sys.argv[1:]
    if a == ["board"]:
        ls = read_board(); print("\n".join(ls) if ls else "board: empty")
    elif a == ["check"]:      # exit 0 = something changed (wake the model), exit 1 = nothing to do
        n = pending(); print(f"changed: {n}" if n else "nothing changed"); sys.exit(0 if n else 1)
    elif a in (["delta"], ["delta", "--full"]):
        r = delta(); print("\n".join(delta_lines(r, "--full" in a)) if r["items"] else "delta: empty")
        if r["full"]: print("FULL SCAN DUE: read the whole board and lists once today")
    else: print("usage: notes.py board | check | delta [--full]"); sys.exit(2)
