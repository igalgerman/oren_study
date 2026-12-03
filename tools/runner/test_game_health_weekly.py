#!/usr/bin/env python3
"""#1069 G12: the weekly Opus verification of game health. Static + pure, no network, no play data.
Proofs: the prompt section in docs/agents/cloud-tasks.md, the ids-only RESULT line, the relay, the silent-26-h note.
Run: python3 tools/runner/test_game_health_weekly.py"""
import os
os.environ["OREN_TEST"] = "1"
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
for must in ("Oren game health (weekly)", "Opus", "Sunday 20:30", "stop at once", "not on main", "Game health (weekly)", "RESULT: GAME HEALTH",
             "confirmed:", "dismissed:", "ids only", "never a number", "/api/log/health?fmt=json", "/api/log/raw", "Hebrew", "never edit"):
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

# ---- silent for 26 h after the slot: ONE note, once per week ----
st = {}
assert W.silent_due(sun + 25 * 3600, None, sun, st) is False                           # not yet
assert W.silent_due(sun + 26 * 3600, None, sun, st) is True                            # 26 h, nothing came
assert W.silent_due(sun + 27 * 3600, None, sun, st) is False                           # once per week
st = {}
assert W.silent_due(sun + 30 * 3600, sun + 3600, sun, st) is False                     # a RESULT line came after the slot
assert W.silent_due(sun + 30 * 3600, sun - 86400, sun, {}) is True                     # an old one does not count
print("ok G12 silent 26 h")

# ---- relay (as the retro relay): a new valid RESULT is told ONCE, a bad line is told as invalid ONCE ----
told = []
c1 = {"id": 1, "body": good, "created_at": "2026-12-06T19:00:00Z"}
st = {}
assert W.relay([c1], st, told.append) == 1 and len(told) == 1
assert "2026-W49" in told[0] and "E1/sHome" in told[0] and "C2/art-draw" in told[0], told
assert W.relay([c1], st, told.append) == 0 and len(told) == 1                          # once
c2 = {"id": 2, "body": "RESULT: GAME HEALTH 2026-W50 confirmed: 4137 kids; dismissed: none", "created_at": "2026-12-13T19:00:00Z"}
assert W.relay([c1, c2], st, told.append) == 0 and len(told) == 2 and "not ids only" in told[1], told   # the bad line is never repeated
assert "4137" not in told[1] and "kids" not in told[1]                                 # and never copied into the note
assert W.relay([c1, c2], st, told.append) == 0 and len(told) == 2
assert W.relay([{"id": 3, "body": "hello"}], st, told.append) == 0 and len(told) == 2   # no RESULT line: nothing
print("ok G12 relay")

# ---- tick: the watchdog step reads the rolling issue, relays once, sends the silent note once ----
sun = W.slot_ts(1_796_000_000 + 3 * 86400)                                              # some Sunday 20:30 slot
def fake_gh(items, comments):
    def gh(path):
        if path.startswith("search/issues"): return {"items": items}
        return comments
    return gh
told = []; st = {}
issue = [{"number": 41, "title": W.ISSUE_TITLE}]
cm = [{"id": 9, "body": good, "created_at": __import__("datetime").datetime.fromtimestamp(sun + 600, __import__("datetime").timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}]
assert W.tick(sun + 3600, st, fake_gh(issue, cm), "o/r", told.append) == "ok" and len(told) == 1
assert W.tick(sun + 3700, st, fake_gh(issue, cm), "o/r", told.append) == "gate"        # at most every 30 min
assert W.tick(sun + 28 * 3600, st, fake_gh(issue, cm), "o/r", told.append) == "ok" and len(told) == 1, "a result came: no silent note, no repeat"
told = []; st = {}
assert W.tick(sun + 27 * 3600, st, fake_gh(issue, []), "o/r", told.append) == "ok" and len(told) == 1 and "no RESULT line" in told[0]
assert W.tick(sun + 29 * 3600, st, fake_gh(issue, []), "o/r", told.append) == "ok" and len(told) == 1, "the silent note is sent ONCE per week"
told = []
assert W.tick(sun + 27 * 3600, {}, fake_gh([], []), "o/r", told.append) == "no issue" and len(told) == 1, "the rolling issue was never created: silent too"
assert W.tick(sun + 27 * 3600, {}, lambda p: 1 / 0, "o/r", told.append) == "error", "a failing read never raises"
assert "game_health_weekly_tick" in (HERE / "watchdog.py").read_text(encoding="utf-8"), "a watchdog step runs it"
print("ok G12 tick")
