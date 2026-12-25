#!/usr/bin/env python3
"""#1069 G12 / #1851: the weekly Opus verification of game health (docs/design/1069-game-health.md section 9; the prompt is the section 'Game health weekly' of
docs/agents/cloud-tasks.md). PC side, like the nightly game retro (game_retro.py, #2434; owner choice A, no claude.ai scheduled task): the watchdog starts ONE headless
read-only run on Sunday 20:30 Israel; the FULL report goes ONLY to the private drop `game-health-<date>` (dot_drop.py) and HOME/reports (private). No Slack with data. #3305: its closed-form
`ACTION: <check> | <area id> | <kind>` lines are filed by Python (game_health_file.file_report; red only is still the engine's rule for the red filer).
  parse_result(text)        the ids-only line of the report: `RESULT: GAME HEALTH <week> confirmed: <ids>; dismissed: <ids>` (told to the orchestrator, ids only)
  slot_ts / week_of_slot    the slot: Sunday 20:30 Israel;  missing_at(slot) = Monday 12:00 Israel
  due / run_once / tick     the watchdog step: start the run when the slot is due, write the drop, ONE alarm `GAME-HEALTH-WEEKLY-MISSING` when no report by Monday 12:00
This replaces the old 'silent' note: a week with a report sends no note at all.
"""
import re, subprocess, sys
import model_pins, testguard
from datetime import timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import israel_time as IT
import game_health_file as F   # only its closed lists (CHECKS, AREA): it never reads play data

SLOT_WEEKDAY, SLOT_HOUR, SLOT_MIN = 6, 20, 30     # Sunday 20:30 Israel
MISSING_H = 15.5     # Sunday 20:30 -> Monday 12:00
TIMEOUT_S = 1800
RETRY_S = 6 * 3600
EVERY_S = 1800
RULE = "GAME-HEALTH-WEEKLY-MISSING"
RUN = subprocess.run         # tests swap in a fake claude
WEEK = r"\d{4}-W\d{2}"
LINE = re.compile(rf"^RESULT: GAME HEALTH ({WEEK}) confirmed: ([^;]*); dismissed: ([^;]*?)\s*$", re.M)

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
    return float(round(now - (il - slot).total_seconds()))     # #3076: a whole second, the same for every `now` inside the slot

def week_of_slot(slot):
    return IT.now_il(slot).strftime("%G-W%V")

def missing_at(slot):
    """Epoch of the Monday 12:00 Israel after the Sunday slot: no report by then = the alarm."""
    return slot + MISSING_H * 3600

def drop_name(date):
    return "game-health-" + date

def prompt_section():
    """The prompt = the section 'Game health weekly' of docs/agents/cloud-tasks.md (the doc is the single source)."""
    text = (HERE.parents[1] / "docs" / "agents" / "cloud-tasks.md").read_text(encoding="utf-8")
    m = re.search(r"^## Game health weekly.*?$(.*?)(?=^## |\Z)", text, re.S | re.M)
    if not m: raise ValueError("cloud-tasks.md has no section 'Game health weekly'")
    return m.group(1).strip()

def build_prompt(week, date):
    return f"Week {week}, Sunday {date}.\n" + prompt_section()

def command():
    import shutil
    return model_pins.pin([shutil.which("claude") or "claude", "-p", "--model", "opus", "--effort", "high", "--no-session-persistence",
            "--tools", "Read,Grep,Glob,Bash", "--allowedTools", "Read", "Grep", "Glob", "Bash(python3 tools/playlog.py:*)", "Bash(git log:*)"])

def ask_claude(prompt, cwd=None):
    """-> (ok, text). One headless read-only run on the PC (the subscription, like game_retro.py)."""
    if testguard.real_claude(RUN): return False, "BLOCKED (#5974): a test started a real claude"
    import runner as R
    import usage_entities as UE; UE.log_start("game_health_weekly", "opus")   # #1482
    try:
        p = RUN(command(), input=prompt, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_S, cwd=str(cwd or R.ROOT), creationflags=R.no_window())
    except subprocess.TimeoutExpired: return False, "timeout"
    except OSError: return False, "could not start claude"
    if p.returncode or not (p.stdout or "").strip(): return False, f"claude exit {p.returncode}"
    return True, p.stdout.strip()

def is_done(st, slot):
    """#3076: the slot has its report. A done_slot one second off the real slot (saved by the old float jitter) still counts."""
    d = st.get("done_slot")
    return isinstance(d, (int, float)) and abs(d - slot) <= 1

def due(now, st):
    """True when the latest Sunday slot has no report in the drop yet and the last failed try is older than RETRY_S."""
    slot = slot_ts(now)
    if is_done(st, slot): return False
    return now - st.get("tried", 0) >= RETRY_S

def run_once(now, st, ask=None, put=None, tell=None, log=lambda m: None, areas=None, fileit=None):
    """The report of the slot's week -> the private drop. Logs ONE neutral line (no content). The ids-only RESULT line (if valid) is told to the
    orchestrator, a line that is not ids only is told once as invalid and never copied. -> 'dropped' | 'failed'."""
    if put is None:
        import dot_drop; put = lambda n, t: dot_drop.call("PUT", n, t)[0]
    slot = slot_ts(now); date = IT.now_il(slot).strftime("%Y-%m-%d"); week = week_of_slot(slot); st["tried"] = now
    ok, text = (ask or ask_claude)(build_prompt(week, date))
    if not ok:
        log(f"game health weekly {week}: the run failed ({text[:60]})"); return "failed"
    status = put(drop_name(date), text)
    if status != 200:
        log(f"game health weekly {week}: the drop did not take the report (HTTP {status})"); return "failed"
    st["done_slot"] = int(slot); st["last_drop"] = now; st["last_date"] = date
    log(f"game health weekly {week}: the report is in the private drop {drop_name(date)} ({len(text)} chars)")
    try:       # #3305
        r = (fileit or F.file_report)(text, drop_name(date), week, now)
        log(f"game health weekly {week}: actions filed {r['filed']}, waiting {r['waiting']}, dropped {r['dropped']}")
    except Exception as e:
        log(f"game health weekly {week}: action filing failed ({type(e).__name__})")
    if tell:
        r = parse_result(text, areas)
        if r:
            tell(f"GAME HEALTH WEEKLY {r['week']}: confirmed {', '.join(r['confirmed']) or 'none'}; dismissed {', '.join(r['dismissed']) or 'none'}. "
                 f"The full report is in the private drop {drop_name(date)}. Only a confirmed RED flag gets an ACTION line, filed by Python (neutral tasks, 3 a day shared); a confirmed yellow one stays on the weekly page.")
        else:
            tell(f"GAME HEALTH WEEKLY {week}: the report in the private drop {drop_name(date)} has no valid ids-only RESULT line (not ids only); the inspector reads the report.")
    return "dropped"

def _save(save):
    try:
        if save: save()
    except Exception: pass

def tick(now, st, alarm, tell=None, launch=None, ask=None, put=None, log=lambda m: None, areas=None, save=None):
    """Watchdog step, at most every 30 min. `alarm(rule, subject, text)` and `tell(text)` injected; `launch(fn)` runs the report off the watchdog thread
    (default: inline). Never raises. -> 'gate' | 'ok' | 'error'."""
    if now - st.get("last", 0) < EVERY_S: return "gate"
    st["last"] = now
    try:
        running = now - st.get("running_at", 0) <= TIMEOUT_S + 120     # a stale flag (crash) frees itself
        if due(now, st) and not running:
            st["running_at"] = now; running = True
            st["tried"] = now; _save(save)                       # #3076: `tried` is on disk before the paid run starts
            def job():
                try:
                    run_once(now, st, ask, put, tell, log, areas)
                finally:
                    st["running_at"] = 0; _save(save)            # #3076: done_slot / last_drop reach disk when the run ends
            (launch or (lambda f: f()))(job)
        slot = slot_ts(now); wk = week_of_slot(slot)
        if not is_done(st, slot) and now >= missing_at(slot) and not running and st.get("missing_week") != wk:
            st["missing_week"] = wk
            alarm(RULE, "game-health-weekly", f"GAME HEALTH WEEKLY {wk}: no report reached the private drop by Monday 12:00 (the Sunday 20:30 PC run failed or did not start; "
                  f"see watchdog.log). The inspector checks it. No owner step.")
        return "ok"
    except Exception:
        return "error"
