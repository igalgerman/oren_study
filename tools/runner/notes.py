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

def note(text, send, now=None, path=None, every_min=None, on=None, board_path_arg=None):
    """send(text)->rc. Urgent or batching off -> send now, rc returned; else queued, returns 0."""
    on, every_min = _cfg(on, every_min)
    if info_only(text): return board(text, board_path_arg)      # #1759: info-only kinds never wake or fill the session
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

if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["board"]:
        ls = read_board(); print("\n".join(ls) if ls else "board: empty")
    else: print("usage: notes.py board"); sys.exit(2)
