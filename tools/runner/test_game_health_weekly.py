#!/usr/bin/env python3
"""#1069 G12 / #1851: the weekly Opus verification of game health, a PC-side watchdog job (owner choice A). Static + pure, no network, no play data.
Proofs: the prompt section in docs/agents/cloud-tasks.md, the ids-only RESULT line, the drop name, a fake clock + fake runner (job starts on Sunday,
report appears in the drop, no alarm; no report by Monday 12:00 = ONE alarm), the watchdog step.
Run: python3 tools/runner/test_game_health_weekly.py"""
import os
os.environ["OREN_TEST"] = "1"
import tempfile as _tf
os.environ["OREN_HOME"] = _tf.mkdtemp()      # #3305: never the real private folder
import re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT / "tools"))
import game_health_weekly as W, israel_time as IT

def il(y, mo, d, h, mi=0):
    """Israel wall clock -> epoch (the offset rule of israel_time)."""
    from datetime import datetime, timezone
    guess = datetime(y, mo, d, h, mi, tzinfo=timezone.utc).timestamp() - 2 * 3600
    return guess - (IT.offset_hours(guess) - 2) * 3600

# ---- the prompt file check: the section names the rules that keep the step private and cheap ----
text = (ROOT / "docs" / "agents" / "cloud-tasks.md").read_text(encoding="utf-8")
m = re.search(r"^## Game health weekly.*?$(.*?)(?=^## |\Z)", text, re.S | re.M)
assert m, "cloud-tasks.md has no section 'Game health weekly'"
sec = m.group(1)
for must in ("not a claude.ai scheduled task", "Opus", "effort high", "Sunday 20:30", "game-health-<date>", "private drop", "no github issue", "RESULT: GAME HEALTH",
             "confirmed:", "dismissed:", "ids only", "never a number", "game_health/page.json", "tools/playlog.py", "Hebrew", "never edit", "Monday 12:00", "only a confirmed RED flag", "stays on the weekly page"):
    assert must.lower() in sec.lower(), f"prompt lacks: {must}"
assert not re.search(r"\b[0-9a-f]{32}\b", sec), "a family id in the prompt"
print("ok G12 prompt section")

# ---- the RESULT line carries only ids ----
good = "RESULT: GAME HEALTH 2026-W49 confirmed: E1/sHome, C2/art-draw; dismissed: K1/add-0"
r = W.parse_result(good)
assert r == {"week": "2026-W49", "confirmed": ["E1/sHome", "C2/art-draw"], "dismissed": ["K1/add-0"]}, r
assert W.parse_result("RESULT: GAME HEALTH 2026-W49 confirmed: none; dismissed: none") == {"week": "2026-W49", "confirmed": [], "dismissed": []}
assert W.parse_result("RESULT: GAME HEALTH 2026-W49 confirmed: E3; dismissed: S3, N4/add-0")["confirmed"] == ["E3"]
assert W.parse_result(good, areas={"sHome", "art-draw", "add-0"}) is not None
assert W.parse_result(good, areas={"sHome"}) is None                                   # an area outside the universe
for bad in ("RESULT: GAME HEALTH 2026-W49 confirmed: E1/sHome; dismissed: K1/add-0 and 4137 sessions",   # extra text
            "RESULT: GAME HEALTH 2026-W49 confirmed: E1/4137; dismissed: none",          # a number as an area
            "RESULT: GAME HEALTH 2026-W49 confirmed: E1/sHome 45%; dismissed: none",     # a percentage
            "RESULT: GAME HEALTH 2026-W49 confirmed: the kid got stuck; dismissed: none",  # free text
            "RESULT: GAME HEALTH 2026-W49 confirmed: Q9/sHome; dismissed: none",         # unknown check id
            "RESULT: GAME HEALTH 2026-49 confirmed: E1/sHome; dismissed: none",          # bad week
            "RESULT: GAME HEALTH 2026-W49 confirmed: E1/sHome; dismissed: none; note: x",  # extra field
            "RESULT: GAME HEALTH 2026-W49 confirmed: E1/sHome",                          # a field missing
            "RESULT: GAME HEALTH 2026-W49 confirmed: E1/12:30; dismissed: none"):        # a time of day
    assert W.parse_result(bad) is None, bad
assert W.parse_result("intro line\n" + good + "\n") is not None                         # found inside a comment
print("ok G12 ids-only RESULT parse")

# ---- the slot: Sunday 20:30 Israel ----
sun = il(2026, 12, 6, 20, 30)                                                           # Sunday 6 Dec 2026
assert IT.now_il(sun).strftime("%a %H:%M") == "Sun 20:30"
assert W.slot_ts(sun + 5 * 3600) == sun and W.slot_ts(sun) == sun
assert W.slot_ts(sun - 60) == sun - 7 * 86400
assert W.week_of_slot(sun) == "2026-W49"

# ---- the drop name and the prompt (= the doc section) ----
assert W.drop_name("2026-12-06") == "game-health-2026-12-06"
import dot_drop; assert dot_drop.NAME.match(W.drop_name("2026-12-06"))
pr = W.build_prompt("2026-W49", "2026-12-06")
assert "2026-W49" in pr and "2026-12-06" in pr and "ids only" in pr and "game_health/page.json" in pr, pr[:200]
print("ok G12 drop name + prompt")

# ---- fake clock + fake runner: Sunday 20:30 starts the job, the report appears in the drop, no alarm ----
sun = il(2026, 12, 6, 20, 30)
mon_noon = il(2026, 12, 7, 12, 0)
assert W.missing_at(sun) == mon_noon
alarms, puts, tells, deferred = [], [], [], []
alarm = lambda rule, subject, text: alarms.append((rule, subject, text))
put = lambda n, t: puts.append((n, t)) or 200
REPORT = "English report of the flags.\n" + good + "\nHebrew paragraph."
ask = lambda p: (True, REPORT)
st = {"since": sun - 3 * 86400, "done_slot": int(sun - 7 * 86400)}
assert W.tick(sun - 3600, st, alarm, tells.append, ask=ask, put=put) == "ok" and puts == [], "Saturday/Sunday before 20:30: nothing starts"
assert W.tick(sun + 120, st, alarm, tells.append, launch=deferred.append, ask=ask, put=put) == "ok" and len(deferred) == 1 and puts == []   # started off the watchdog thread
deferred[0]()
assert puts and puts[0][0] == "game-health-2026-12-06" and puts[0][1] == REPORT, puts
assert st["done_slot"] == int(sun) and st["last_drop"] == sun + 120 and st["last_date"] == "2026-12-06", st
assert len(tells) == 1 and "2026-W49" in tells[0] and "E1/sHome" in tells[0] and "page.json" not in tells[0], tells    # ids only go to the orchestrator
assert "only a confirmed red flag" in tells[0].lower() and "a confirmed yellow one stays on the weekly page" in tells[0], tells   # #3077 note wording
assert W.tick(sun + 120 + 60, st, alarm, tells.append) == "gate"
assert W.tick(sun + 3 * 3600, st, alarm, tells.append, launch=deferred.append, ask=ask, put=put) == "ok" and len(deferred) == 1 and len(puts) == 1, "the slot is done: no second run"
assert W.tick(mon_noon + 3600, st, alarm, tells.append, ask=ask, put=put) == "ok" and alarms == [], "the report came: no 'silent' alarm"
print("ok G12 job starts on Sunday, the report reaches the drop, no alarm")

# ---- missing: the job fails -> retry after 6 h; no report by Monday 12:00 = ONE alarm ----
alarms.clear(); puts.clear(); tells.clear(); deferred.clear()
st = {"done_slot": int(sun - 7 * 86400)}
down = lambda p: (False, "claude exit 1")
assert W.tick(sun + 60, st, alarm, tells.append, ask=down, put=put) == "ok" and puts == [] and alarms == []
assert W.tick(sun + 3 * 3600, st, alarm, tells.append, ask=down, put=put) == "ok" and alarms == [], "6 h retry gate: not tried again yet"
assert "done_slot" in st and st["done_slot"] == int(sun - 7 * 86400)
assert W.tick(mon_noon - 600, st, alarm, tells.append, ask=down, put=put) == "ok" and alarms == [], "before Monday 12:00 no alarm"
assert W.tick(mon_noon + 1300, st, alarm, tells.append, ask=down, put=put) == "ok"
assert len(alarms) == 1 and alarms[0][0] == "GAME-HEALTH-WEEKLY-MISSING" and "2026-W49" in alarms[0][2], alarms
assert "state" not in alarms[0][2] and not re.search(r"\d+\s*%", alarms[0][2])
assert W.tick(mon_noon + 7200, st, alarm, tells.append, ask=down, put=put) == "ok" and len(alarms) == 1, "ONE alarm per week"
assert W.tick(mon_noon + 8 * 3600, st, alarm, tells.append, ask=ask, put=put) == "ok" and puts and st["done_slot"] == int(sun), "a late retry still delivers the report"
assert len(alarms) == 1
# a run still going (flag) when Monday noon comes: no alarm, the job is not started twice
alarms.clear(); st = {"done_slot": int(sun - 7 * 86400), "running_at": mon_noon}
assert W.tick(mon_noon + 60, st, alarm, tells.append, launch=deferred.append, ask=ask, put=put) == "ok" and alarms == [] and deferred == []
# the drop refuses (no key): not a report, retried, alarm at Monday noon
alarms.clear(); st = {"done_slot": int(sun - 7 * 86400)}
assert W.run_once(sun + 60, st, ask=ask, put=lambda n, t: 401) == "failed" and st["done_slot"] == int(sun - 7 * 86400)
# a report with no valid ids line is still dropped, and the orchestrator is told ONCE that the line is not ids only (never copied)
tells.clear(); st = {}
bad = "report\nRESULT: GAME HEALTH 2026-W49 confirmed: 4137 kids; dismissed: none"
assert W.run_once(sun + 60, st, ask=lambda p: (True, bad), put=put, tell=tells.append) == "dropped" and len(tells) == 1 and "not ids only" in tells[0] and "4137" not in tells[0], tells
assert W.tick(sun, {}, lambda *a: 1 / 0, tells.append, ask=ask, put=lambda *a: 1 / 0) in ("ok", "error")   # never raises
print("ok G12 retry, one alarm by Monday 12:00, no repeat")

# ---- the watchdog runs the step; the registry proof is not pending any more ----
wd = (HERE / "watchdog.py").read_text(encoding="utf-8")
assert "game_health_weekly_tick" in wd and "GW.tick(" in wd and "threading.Thread" in wd.split("def game_health_weekly_tick")[1].split("_gr = {}")[0], "a watchdog step starts the job off-thread"
reg = (HERE / "reports.toml").read_text(encoding="utf-8")
blk = reg.split("[report.game_health_weekly]")[1].split("[report.")[0]
assert 'json_key = "last_drop"' in blk and not re.search(r"^pending\s*=", blk, re.M), "registry checks it now"
print("ok G12 watchdog step + registry")

# ---- #3076: no repeat run for a slot that has a report ----
import json, random
sun = il(2026, 12, 6, 20, 30)
random.seed(3076)
for _ in range(3000):                                   # every fractional `now` inside one slot gives the same whole second
    n = sun + random.uniform(0, 7 * 86400 - 1)
    assert W.slot_ts(n) == sun and W.slot_ts(n) == int(W.slot_ts(n)), (n, W.slot_ts(n))
for _ in range(500):                                    # a finished slot is never due until the next slot, and the alarm stays quiet
    n = sun + random.uniform(0, 7 * 86400 - 1)
    assert not W.due(n, {"done_slot": int(sun), "tried": sun}), n
    al = []; W.tick(n, {"done_slot": int(sun), "tried": sun}, lambda *a: al.append(a)); assert al == [], n
assert W.due(sun + 7 * 86400 + 1, {"done_slot": int(sun), "tried": sun}), "the next slot is due"
off = {"done_slot": int(sun) + 1, "tried": sun}         # one second off on disk still counts as done
off2 = {"done_slot": int(sun) - 1, "tried": sun}
for n in (sun + 5.3, sun + 3600.7, sun + 86400.2):
    assert not W.due(n, off) and not W.due(n, off2)
al = []; W.tick(il(2026, 12, 7, 13, 0), dict(off), lambda *a: al.append(a)); assert al == []
assert W.due(sun + 60.5, {"tried": 0}), "a slot with no report still runs"
# a restart (state reloaded from disk) at the start and at the end of a background run starts no repeat run
import tempfile
disk = Path(tempfile.mkdtemp()) / "s.json"; saves = []
live = {}
def save(): disk.write_text(json.dumps(live)); saves.append(json.loads(disk.read_text()))
deferred = []; puts2 = []
W.tick(sun + 100.4, live, lambda *a: None, launch=deferred.append, ask=lambda p: (True, "R"), put=lambda n, t: puts2.append(n) or 200, save=save)
assert json.loads(disk.read_text()).get("tried") == sun + 100.4, "tried is on disk when the run is launched"
assert W.tick(sun + 100.4 + 1800.3, json.loads(disk.read_text()), lambda *a: None, launch=deferred.append, ask=lambda p: (True, "R"), put=lambda n, t: puts2.append(n) or 200) == "ok" and len(deferred) == 1, "restart at the start: no repeat"
deferred[0]()
d = json.loads(disk.read_text())
assert d["done_slot"] == int(sun) and d["last_drop"] == sun + 100.4 and d["running_at"] == 0, d      # on disk when the run ends
assert W.tick(sun + 100.4 + 1800.3, d, lambda *a: None, launch=deferred.append, ask=lambda p: (True, "R"), put=lambda n, t: puts2.append(n) or 200) == "ok" and len(deferred) == 1 and len(puts2) == 1, "restart at the end: no repeat"
# a failed run is still retried after 6 h
f = {}; W.run_once(sun + 60, f, ask=lambda p: (False, "x"), put=put)
assert not W.due(sun + 3 * 3600, f) and W.due(sun + 60 + 6 * 3600 + 1, f)
print("ok #3076 no repeat runs: whole-second slot, off-by-one done_slot, state on disk at start and end")

# ---- #3305: the weekly verifier's ACTION lines are filed by Python; the doc no longer says 'not filed' ----
import re as _re
assert "ACTION: <check id> | <area id> | <kind>" in W.build_prompt("2026-W49", "2026-12-06")
assert "not filed" not in W.prompt_section().lower()
logs3 = []; seen3 = []
assert W.run_once(sun, {}, ask=lambda p: (True, "RESULT: GAME HEALTH 2026-W49 confirmed: E1/sHome; dismissed: none\nACTION: E1 | sHome | error"), put=lambda n, t: 200,
                  log=logs3.append, fileit=lambda text, name, week, n: seen3.append((name, week)) or {"filed": 1, "waiting": 0, "dropped": 0}) == "dropped"
assert seen3 and seen3[0][0].startswith("game-health-") and _re.fullmatch(r"\d{4}-W\d{2}", seen3[0][1]) and any("actions filed 1" in l for l in logs3)
assert W.run_once(sun, {}, ask=lambda p: (True, "R"), put=lambda n, t: 200, fileit=lambda *a: 1 / 0) == "dropped", "a filing crash never fails the drop"
print("ok #3305 weekly ACTION filing")
