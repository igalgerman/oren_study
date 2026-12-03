#!/usr/bin/env python3
"""#1069 G12: the weekly Opus verification of game health (docs/design/1069-game-health.md section 9; the prompt is in docs/agents/cloud-tasks.md,
section 'Game health weekly'). This module holds only the PC side, and it touches NO play data and writes NO GitHub:
  parse_result(text)        the ONE GitHub line of the cloud task: `RESULT: GAME HEALTH <week> confirmed: <ids>; dismissed: <ids>`, ids only
  slot_ts / week_of_slot    the task's slot: Sunday 20:30 Israel
  silent_due(...)           True ONCE per week when 26 h passed after the slot with no RESULT line (ONE note to the orchestrator, never the owner, #899)
  relay(comments, st, tell) like the retro relay: a new RESULT line is told once to the orchestrator; a line that is not ids only is told once as invalid, never copied
The watchdog (not this file) reads the rolling issue `Game health (weekly)` and calls these; `tell` is an injected function.
"""
import re, sys
from datetime import timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import israel_time as IT
import game_health_file as F   # only its closed lists (CHECKS, AREA): it never reads play data

ISSUE_TITLE = "Game health (weekly)"
SLOT_WEEKDAY, SLOT_HOUR, SLOT_MIN = 6, 20, 30     # Sunday 20:30 Israel
SILENT_H = 26
WEEK = r"\d{4}-W\d{2}"
LINE = re.compile(rf"^RESULT: GAME HEALTH ({WEEK}) confirmed: ([^;]*); dismissed: ([^;]*?)\s*$", re.M)
MARK = re.compile(r"^RESULT: GAME HEALTH\b", re.M)

def _ids(field, areas=None):
    """'E1/sHome, C2' | 'none' -> list of ids, or None when anything is not an id (free text, a number, a time, an unknown check or area)."""
    field = field.strip()
    if field == "none": return []
    out = []
    for tok in [t.strip() for t in field.split(",")]:
        check, _, area = tok.partition("/")
        if check not in F.CHECKS: return None
        if "/" in tok:
            if not F.AREA.fullmatch(area) or re.fullmatch(r"[\d.:\-]+", area): return None
            if areas is not None and area not in areas: return None
        out.append(tok)
    return out

def parse_result(text, areas=None):
    """-> {week, confirmed, dismissed} of the first valid RESULT line in `text`, or None. Only ids: a check id (E1) or `check/area` (E1/sHome),
    or the word none. `areas` (optional) = the ids of the game's universe.json; an area outside it is invalid."""
    for m in LINE.finditer(text or ""):
        c, d = _ids(m.group(2), areas), _ids(m.group(3), areas)
        if c is not None and d is not None: return {"week": m.group(1), "confirmed": c, "dismissed": d}
    return None

def slot_ts(now):
    """Epoch of the latest Sunday 20:30 Israel at or before `now`."""
    il = IT.now_il(now)
    slot = il.replace(hour=SLOT_HOUR, minute=SLOT_MIN, second=0, microsecond=0) - timedelta(days=(il.weekday() - SLOT_WEEKDAY) % 7)
    if slot > il: slot -= timedelta(days=7)
    return now - (il - slot).total_seconds()

def week_of_slot(slot):
    return IT.now_il(slot).strftime("%G-W%V")

def silent_due(now, last_result_ts, slot, st=None):
    """True once per week: SILENT_H hours after the slot and no RESULT line at or after the slot. `st` (a dict) remembers the week it fired for."""
    if now - slot < SILENT_H * 3600: return False
    if last_result_ts is not None and last_result_ts >= slot: return False
    st = {} if st is None else st
    wk = week_of_slot(slot)
    if st.get("silent_week") == wk: return False
    st["silent_week"] = wk
    return True

def relay(comments, st, tell, areas=None):
    """comments = [{id, body, ...}] of the rolling issue. A new valid RESULT line -> ONE note to the orchestrator; an invalid one -> ONE note
    (it names no content). Each comment id is handled once (st['seen']). -> the number of valid results told."""
    seen = st.setdefault("seen", []); told = 0
    for c in comments or []:
        cid, body = c.get("id"), c.get("body") or ""
        if cid in seen or not MARK.search(body): continue
        seen.append(cid)
        r = parse_result(body, areas)
        if r is None:
            tell(f"GAME HEALTH WEEKLY: a RESULT line on '{ISSUE_TITLE}' is not ids only (comment {cid}); the verification must post ids, never numbers or words (docs/agents/cloud-tasks.md, Game health weekly).")
            continue
        told += 1
        tell(f"GAME HEALTH WEEKLY {r['week']}: confirmed {', '.join(r['confirmed']) or 'none'}; dismissed {', '.join(r['dismissed']) or 'none'}. "
             f"A confirmed flag with no neutral issue yet goes to tools/game_health_file.py by the same ids.")
    return told

EVERY_S = 1800

def _ts(iso):
    from datetime import datetime, timezone
    return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).replace(tzinfo=None).replace(tzinfo=timezone.utc).timestamp() if iso and str(iso).endswith("Z") else datetime.fromisoformat(str(iso)).timestamp()

def tick(now, st, gh, repo, tell, areas=None):
    """The watchdog step (G12), at most every 30 min: read the comments of the rolling issue (`gh(path)` = a REST read, injected), relay a new RESULT line,
    and send the ONE 'silent' note when the Sunday 20:30 slot is 26 h behind with no RESULT line. Never raises. -> 'gate' | 'no issue' | 'ok' | 'error'."""
    if now - st.get("last", 0) < EVERY_S: return "gate"
    st["last"] = now
    try:
        import urllib.parse
        q = urllib.parse.quote(f'repo:{repo} is:issue in:title "{ISSUE_TITLE}"')
        found = [i for i in (gh(f"search/issues?q={q}") or {}).get("items") or [] if i.get("title") == ISSUE_TITLE]
        slot = slot_ts(now)
        if not found:
            last = None
        else:
            n = max(found, key=lambda i: int(i.get("number", 0)))["number"]
            comments = gh(f"repos/{repo}/issues/{n}/comments?per_page=100") or []
            relay([{"id": c.get("id"), "body": c.get("body")} for c in comments], st, tell, areas)
            stamps = [_ts(c.get("created_at")) for c in comments if parse_result(c.get("body") or "", areas)]
            last = max(stamps) if stamps else None
        if silent_due(now, last, slot, st):
            tell(f"GAME HEALTH WEEKLY {week_of_slot(slot)}: no RESULT line on '{ISSUE_TITLE}' 26 h after the Sunday 20:30 slot. "
                 f"The scheduled task `Oren game health (weekly)` did not run or failed; check it (no owner step).")
        return "ok" if found else "no issue"
    except Exception:
        return "error"
